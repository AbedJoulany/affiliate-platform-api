import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ProductsTable } from "./ProductsTable";
import type { Product, ProductTableColumn } from "../types/api";

vi.mock("next/image", () => ({
  default: ({ fill, ...props }: Record<string, unknown>) => (
    <span data-has-fill={Boolean(fill)} {...props} />
  ),
}));
vi.mock("@/components/common/ProductImageHoverPreview", () => ({
  ProductImageHoverPreview: () => null,
  useProductImageHover: () => ({
    payload: null,
    show: vi.fn(),
    move: vi.fn(),
    hide: vi.fn(),
  }),
}));
vi.mock("@/components/common/ProductAiScoreCell", () => ({
  ProductAiScoreCell: () => <span>80</span>,
}));
vi.mock("./ProductActionsMenu", () => ({
  ProductActionsMenu: () => <button type="button">إجراءات المنتج</button>,
}));
vi.mock("./ProductHealthBadges", () => ({
  ProductHealthBadges: () => <span>جاهز</span>,
}));

const product: Product = {
  id: "product-1",
  aliexpress_product_id: "ali-1",
  title: "عنوان منتج طويل جدًا يجب أن يلتف بين الكلمات دون كسر كل حرف منفردًا",
  description: "وصف",
  price: 19.99,
  original_price: 29.99,
  discount: 33,
  rating: 4.8,
  sales: 123,
  reviews: 10,
  image_url: "https://example.com/product.jpg",
  gallery_images: null,
  product_url: "https://example.com/product",
  affiliate_url: "https://example.com/affiliate?tracking=long-value",
  category: "أدوات",
  store_name: "متجر اختباري",
  currency: "USD",
  commission_rate: 5,
  shipping_info: null,
  score: 80,
  status: "active",
  last_synced_at: null,
  created_at: "2026-12-05T10:00:00Z",
  updated_at: "2026-12-05T10:00:00Z",
};

const columns: ProductTableColumn[] = [
  "product",
  "price",
  "rating",
  "sales",
  "score",
  "status",
  "actions",
];

describe("ProductsTable responsive layout", () => {
  it("renders a readable mobile card while preserving accessible actions", () => {
    render(
      <ProductsTable
        items={[product]}
        selectedProductIds={[]}
        allSelected={false}
        density="comfortable"
        visibleColumns={columns}
        queueIndex={new Map()}
        canManage
        onToggle={vi.fn()}
        onToggleAll={vi.fn()}
        onPreview={vi.fn()}
        onGenerate={vi.fn()}
        onDelete={vi.fn()}
      />,
    );

    const mobile = screen.getByRole("region", {
      name: "عرض المنتجات على الجوال",
    });
    expect(mobile).toHaveClass("sm:hidden");
    expect(within(mobile).getByText(product.title)).toBeInTheDocument();
    expect(within(mobile).getByText(/19\.99/)).toBeInTheDocument();
    expect(
      within(mobile).getByRole("checkbox", { name: `تحديد ${product.title}` }),
    ).toBeInTheDocument();
    expect(
      within(mobile).getByRole("button", { name: "إجراءات المنتج" }),
    ).toBeInTheDocument();
  });
});
