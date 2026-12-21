import { expect, test, type Page } from "@playwright/test";
import { openView, seriousAxe, setTheme, watchErrors } from "./support";

const STEPS = [
  "triage",
  "furniture",
  "tree",
  "leaves",
  "arms",
  "write",
  "verify",
  "refuse",
] as const;

/** Scroll until the step's text sits in the reading band, then wait for the stage to follow. */
async function toStep(page: Page, id: string) {
  await page.evaluate((id) => {
    const li = document.querySelector(
      `.steps li[data-id="${id}"]`,
    ) as HTMLElement;
    const r = li.getBoundingClientRect();
    const band = window.matchMedia("(max-width: 900px)").matches ? 0.65 : 0.5;
    window.scrollTo(
      0,
      window.scrollY + r.top + r.height / 2 - innerHeight * band,
    );
  }, id);
  await expect(page.locator(".stage")).toHaveAttribute("data-step", id);
}

test("story: scrolling walks the stage through all eight steps, no errors, axe clean on the way", async ({
  page,
}) => {
  const errors = watchErrors(page);
  await openView(page, "/", /Nothing without/);
  for (const id of STEPS) await toStep(page, id);
  await expect(
    page.getByRole("img", { name: /Stamp: Nicht in Ihren Dokumenten/ }),
  ).toBeVisible();
  expect(await seriousAxe(page)).toEqual([]);
  await toStep(page, "arms");
  await expect(page.locator(".plate--arms")).toBeVisible();
  await expect(page.locator(".plate--refuse")).toBeHidden(); // its fade-out has finished
  expect(await seriousAxe(page)).toEqual([]);
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth -
      document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
  expect(errors).toEqual([]);
});

test("story under reduced motion: no GSAP, every step in its end state, the verifier complete", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const requested: string[] = [];
  page.on("request", (r) => requested.push(r.url()));
  await openView(page, "/", /Nothing without/);
  await toStep(page, "verify");
  const n = await page.locator(".verify .c").count();
  expect(n).toBeGreaterThan(100);
  await expect(page.locator(".verify .c.ok")).toHaveCount(n);
  await expect(page.locator(".vnum")).toHaveText(String(n));
  await expect(page.locator(".verify .verdict")).toBeVisible();
  const vars = await page
    .locator(".stage")
    .evaluate((el) =>
      ["--v", "--scan", "--typed"].map((v) =>
        getComputedStyle(el).getPropertyValue(v).trim(),
      ),
    );
  expect(vars).toEqual(["1", "1", "1"]);
  expect(requested.some((u) => /\/(gsap|ScrollTrigger)-/.test(u))).toBe(false);
});

test("story: every why links to where it is checked, and measured values come from the exported runs", async ({
  page,
}) => {
  await openView(page, "/", /Nothing without/);
  await expect(page.locator(".why")).toHaveCount(9);
  await expect(page.locator(".why__link")).toHaveCount(9);
  const values = await page.locator(".why__m dd").allTextContents();
  expect(values.length).toBeGreaterThan(0);
  expect(values.some((v) => /\d/.test(v))).toBe(true);
  const body = await page.locator("body").innerText();
  for (const old of ["0.84", "66/66", "13/13"]) expect(body).not.toContain(old);
});

/* Review screenshots (FN_SHOTS=1): several scroll positions, light and dark, both sizes. */
for (const theme of ["light", "dark"] as const) {
  test(`story shots (${theme})`, async ({ page }, info) => {
    test.skip(
      !process.env.FN_SHOTS,
      "set FN_SHOTS=1 to take review screenshots",
    );
    const dir = process.env.FN_SHOTS_DIR ?? "test-results/shots";
    const w = info.project.name === "desktop" ? 1440 : 390;
    await setTheme(page, theme);
    await openView(page, "/", /Nothing without/);
    await page.screenshot({ path: `${dir}/p5b-story-${theme}-${w}-hero.png` });
    for (const id of [
      "triage",
      "tree",
      "leaves",
      "arms",
      "write",
      "verify",
      "refuse",
    ]) {
      await toStep(page, id);
      await page.waitForTimeout(900);
      await page.screenshot({
        path: `${dir}/p5b-story-${theme}-${w}-${id}.png`,
      });
    }
    await page.locator("#why").scrollIntoViewIfNeeded();
    await page.waitForTimeout(500);
    await page.screenshot({ path: `${dir}/p5b-story-${theme}-${w}-whys.png` });
  });
}
