from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    USER = "user"


class ProductStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    INACTIVE = "inactive"
    ARCHIVED = "archived"


class BotPermissionStatus(StrEnum):
    UNKNOWN = "unknown"
    PENDING = "pending"
    GRANTED = "granted"
    PARTIAL = "partial"
    DENIED = "denied"


class AIProviderType(StrEnum):
    OPENAI = "openai"
    GEMINI = "gemini"


class ContentType(StrEnum):
    SOCIAL = "social"
    DESCRIPTION = "description"
    TELEGRAM = "telegram"
    FACEBOOK = "facebook"
    BLOG = "blog"
    EMAIL = "email"


class ToneProfile(StrEnum):
    PROFESSIONAL = "professional"
    FRIENDLY = "friendly"
    LUXURY = "luxury"
    TECHNICAL = "technical"
    URGENT = "urgent"
    MINIMAL = "minimal"
    PERSUASIVE = "persuasive"
    FUNNY = "funny"


class ContentLanguage(StrEnum):
    AR = "ar"
    EN = "en"
    FR = "fr"
    DE = "de"


class ContentLength(StrEnum):
    SHORT = "short"
    MEDIUM = "medium"
    LONG = "long"


class QueueStatus(StrEnum):
    DRAFT = "draft"
    QUEUED = "queued"
    SCHEDULED = "scheduled"
    PUBLISHED = "published"
    FAILED = "failed"


class FacebookPageValidationStatus(StrEnum):
    UNKNOWN = "unknown"
    VALID = "valid"
    INVALID = "invalid"


class WorkspaceMembershipRole(StrEnum):
    OWNER = "owner"
    MEMBER = "member"


class AutomationProvider(StrEnum):
    TELEGRAM = "telegram"
    FACEBOOK = "facebook"


class AutomationFrequency(StrEnum):
    DAILY = "daily"


class AutomationExecutionState(StrEnum):
    DISABLED = "disabled"
    CONFIGURED_NOT_READY = "configured_not_ready"
    CONFIGURED_READY_NOT_ACTIVE = "configured_ready_not_active"
    ACTIVE = "active"
    BLOCKED = "blocked"
