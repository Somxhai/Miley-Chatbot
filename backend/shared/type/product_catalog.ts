import { z } from "npm:zod";

export const ProductCatalogSchema = z.object({
  product_id: z.string(),
  product_name: z.string(),
  catagory: z.string(),
  supplier_id: z.string(),
  supplier_name: z.string(),
  stock_quantity: z.number(),
  reorder_level: z.number(),
  reorder_quantity: z.number(),
  unit_price: z.number(),
  date_received: z.string(),
  last_order_date: z.string(),
  expiration_date: z.string(),
  warehouse_location: z.string(),
  sales_volume: z.number(),
  inventory_turnover_rate: z.number(),
  status: z.string(),
});

// You can also create a schema for an array of products
export const ProductCatalogArraySchema = z.array(ProductCatalogSchema);

export type ProductCatalog = z.infer<typeof ProductCatalogSchema>;
