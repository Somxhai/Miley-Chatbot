import {
  ProductCatalog,
  ProductCatalogArraySchema,
} from "@shared/type/product_catalog.ts";

import { getSecrets } from "@shared/secrets.ts";
import { uploadToS3 } from "@shared/s3.ts";

const secret = await getSecrets();

export const getProductCatalogFromAPI = async (
  limit = 100,
): Promise<ProductCatalog[]> => {
  const SEVEN_ELEVEN_API_URL = secret.SEVEN_ELEVEN_API_URL;
  if (!SEVEN_ELEVEN_API_URL) {
    throw new Error("SEVEN_ELEVEN_API_URL is not defined in env");
  }

  const allProducts: ProductCatalog[] = [];
  let cursor: string | undefined = undefined;

  while (true) {
    // Suggestion 1: Use URL and URLSearchParams for safer URL construction
    const url = new URL(`${SEVEN_ELEVEN_API_URL}/product/catalog`);
    url.searchParams.append("limit", String(limit));
    if (cursor) {
      url.searchParams.append("cursor", cursor);
    }

    const response = await fetch(url.toString(), {
      method: "GET",
      headers: {
        "Content-Type": "application/json",
      },
      // Suggestion 2: 'body' is not needed for a GET request
    });

    if (!response.ok) {
      throw new Error(`Failed to fetch catalog: ${response.status}`);
    }

    const data = await response.json();

    const validationResult = ProductCatalogArraySchema.safeParse(data.products);
    if (!validationResult.success) {
      // Suggestion 3: Throw a more detailed error on validation failure
      console.error("API validation error:", validationResult.error.flatten());
      throw new Error(
        `Invalid product catalog data from API: ${validationResult.error.message}`,
      );
    }

    const products = validationResult.data;
    allProducts.push(...products);

    if (!data.nextCursor) {
      break;
    }
    cursor = data.nextCursor;
  }

  return allProducts;
};

Deno.serve(async (req) => {
  const date = new Date();
  const timestamp = date.toISOString().replace(/[:.]/g, "-");
  const productCatalogs = await getProductCatalogFromAPI();
  await uploadToS3(
    JSON.stringify(productCatalogs),
    secret.INGESTION_S3_BUCKET,
    "ingestion/product/catalog/product_catalog_" + timestamp,
  );
  return new Response(JSON.stringify(productCatalogs, null, 2), {
    headers: { "Content-Type": "application/json" },
  });
});
