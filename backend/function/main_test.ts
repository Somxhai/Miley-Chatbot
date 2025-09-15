import { assert, assertEquals } from "@std/assert";
import { getProductCatalogFromAPI } from "./main.ts";

Deno.test(async function ingestionTest() {
  const ingestionData = await getProductCatalogFromAPI();
  console.log(ingestionData);
  assert(ingestionData);
});
