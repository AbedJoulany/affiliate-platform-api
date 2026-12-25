from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.factory import get_ai_provider
from app.ai.product_context import ProductContext
from app.ai.prompts import build_marketing_prompt
from app.ai.url_fetcher import ProductURLFetcher
from app.ai.usage import ProviderUsage
from app.core.enums import (
    AIProviderType,
    ContentLanguage,
    ContentLength,
    ContentType,
    ToneProfile,
)
from app.models.product import Product
from app.repositories.product import ProductRepository
from app.schemas.ai_content import GenerateContentResponse
from app.services.exceptions import AIProviderError, NotFoundError


class AIContentService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.product_repo = ProductRepository(session)
        self.url_fetcher = ProductURLFetcher()

    async def generate_marketing_content(
        self,
        *,
        product_id: UUID | None = None,
        url: str | None = None,
        provider: AIProviderType | None = None,
        content_type: ContentType = ContentType.TELEGRAM,
        tone: ToneProfile = ToneProfile.PERSUASIVE,
        language: ContentLanguage = ContentLanguage.AR,
        length: ContentLength = ContentLength.MEDIUM,
        instruction_modifiers: list[str] | None = None,
    ) -> GenerateContentResponse:
        if product_id is not None:
            context = await self._context_from_product_id(product_id)
        else:
            context = await self._context_from_url(str(url))

        return await self._generate_from_context(
            context,
            provider=provider,
            content_type=content_type,
            tone=tone,
            language=language,
            length=length,
            instruction_modifiers=instruction_modifiers,
        )

    async def generate_for_product(
        self,
        product: Product,
        *,
        provider: AIProviderType,
        content_type: ContentType,
        tone: ToneProfile,
        language: ContentLanguage,
        length: ContentLength,
        allow_retries: bool = True,
    ) -> GenerateContentResponse:
        """Generate from a server-validated catalog product without URL fetching."""
        return await self._generate_from_context(
            ProductContext.from_product(product),
            provider=provider,
            content_type=content_type,
            tone=tone,
            language=language,
            length=length,
            instruction_modifiers=[],
            allow_retries=allow_retries,
        )

    async def generate_for_product_with_usage(
        self,
        product: Product,
        *,
        provider: AIProviderType,
        content_type: ContentType,
        tone: ToneProfile,
        language: ContentLanguage,
        length: ContentLength,
        max_output_tokens: int,
        max_total_tokens: int | None = None,
    ) -> tuple[GenerateContentResponse, ProviderUsage]:
        """Internal automation-only path; public/manual schemas remain unchanged."""
        context = ProductContext.from_product(product)
        ai_provider = get_ai_provider(provider)
        prompt = build_marketing_prompt(
            context,
            content_type=content_type,
            tone=tone,
            language=language,
            length=length,
            instruction_modifiers=[],
        )
        if max_total_tokens is not None:
            # Conservative pre-submission guard. Provider usage is still
            # settled afterward, but a pilot request is never sent when the
            # prompt estimate alone would exceed its 6,000-token envelope.
            estimated_input_tokens = (len(prompt) + 255) // 2
            if estimated_input_tokens + max_output_tokens > max_total_tokens:
                raise AIProviderError(
                    "Pilot AI input estimate exceeds the total token limit",
                    category="ai_pilot_input_token_limit_exceeded",
                )
        generated = await ai_provider.generate_content_with_usage(
            prompt,
            max_output_tokens=max_output_tokens,
        )
        response = GenerateContentResponse(
            product_id=context.product_id,
            source_url=None,
            provider=AIProviderType(ai_provider.name),
            content=generated.content,
            content_type=content_type,
            tone=tone,
            language=language,
            length=length,
        )
        return response, generated.usage

    async def _generate_from_context(
        self,
        context: ProductContext,
        *,
        provider: AIProviderType | None,
        content_type: ContentType,
        tone: ToneProfile,
        language: ContentLanguage,
        length: ContentLength,
        instruction_modifiers: list[str] | None,
        allow_retries: bool = True,
    ) -> GenerateContentResponse:

        ai_provider = get_ai_provider(provider)
        prompt = build_marketing_prompt(
            context,
            content_type=content_type,
            tone=tone,
            language=language,
            length=length,
            instruction_modifiers=instruction_modifiers or [],
        )
        if allow_retries:
            content = await ai_provider.generate_content(prompt)
        else:
            content = await ai_provider.generate_content(prompt, allow_retries=False)

        return GenerateContentResponse(
            product_id=context.product_id,
            source_url=context.product_url if context.product_id is None else None,
            provider=AIProviderType(ai_provider.name),
            content=content,
            content_type=content_type,
            tone=tone,
            language=language,
            length=length,
        )

    async def _context_from_product_id(self, product_id: UUID) -> ProductContext:
        product = await self.product_repo.get_by_id(product_id)
        if not product:
            raise NotFoundError("Product not found")
        return ProductContext.from_product(product)

    async def _context_from_url(self, url: str) -> ProductContext:
        normalized_url = url.strip()

        existing = await self.product_repo.get_by_product_url(normalized_url)
        if existing:
            return ProductContext.from_product(existing)
        existing = await self.product_repo.get_by_affiliate_url(normalized_url)
        if existing:
            return ProductContext.from_product(existing)

        metadata = await self.url_fetcher.fetch(normalized_url)
        return ProductContext.from_url_metadata(
            url=metadata.url,
            title=metadata.title,
            description=metadata.description,
            image_url=metadata.image_url,
        )
