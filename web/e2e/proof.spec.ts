import { expect, test } from "@playwright/test";
import { openView, seriousAxe, watchErrors } from "./support";

test("proof: the exported test runs fill the headline cards and the run record, links to the pre-registration", async ({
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
  // the run record tables come from the exported files: every test run, the dev grid, and what is not recorded
  for (const value of [
    "20261221-201824_eval-test_a72f3f30",
    "67 of 112",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "0.686 (0.580–0.790)",
    "grade_low_min 0.61",
    'Local (Ollama): no test-split run is recorded, so its cells show "—".',
    "No run on the redistributable slice is recorded",
  ])
    expect(body).toContain(value);
  expect(body).not.toContain("no recorded run yet");
  for (const old of ["0.84", "66/66", "13/13"]) expect(body).not.toContain(old);
  expect(await seriousAxe(page)).toEqual([]);
  expect(errors).toEqual([]);
});
