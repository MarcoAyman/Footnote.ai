import { expect, test } from "@playwright/test";
import { openView, seriousAxe, watchErrors } from "./support";

test("proof: the exported test runs fill the headline cards, links to the pre-registration", async ({
  page,
}) => {
  const errors = watchErrors(page);
  await openView(page, "/proof", /The proof page/);
  const heads = await page.locator(".hcard__v").allTextContents();
  expect(heads.length).toBe(3);
  expect(heads.every((t) => t.trim() !== "" && t.trim() !== "—")).toBe(true);
  const body = await page.locator("body").innerText();
  for (const value of ["0.658", "61.6", "96.4"]) expect(body).toContain(value);
  await expect(
    page.getByRole("link", { name: /PREREGISTRATION/ }),
  ).toHaveAttribute("href", /testset-de_v1-frozen/);
  for (const old of ["0.84", "66/66", "13/13"]) expect(body).not.toContain(old);
  expect(await seriousAxe(page)).toEqual([]);
  expect(errors).toEqual([]);
});
