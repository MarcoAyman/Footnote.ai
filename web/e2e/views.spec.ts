import { expect, test } from "@playwright/test";
import { VIEWS, openView, seriousAxe, setTheme, watchErrors } from "./support";

for (const v of VIEWS) {
  for (const theme of ["light", "dark"] as const) {
    test(`${v.path} (${theme}): renders, no console errors, no sideways scroll, axe clean`, async ({
      page,
    }) => {
      const errors = watchErrors(page);
      await setTheme(page, theme);
      await openView(page, v.path, v.h1);
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      const overflow = await page.evaluate(
        () =>
          document.documentElement.scrollWidth -
          document.documentElement.clientWidth,
      );
      expect(overflow, "sideways scroll").toBeLessThanOrEqual(0);
      expect(await seriousAxe(page)).toEqual([]);
      expect(errors).toEqual([]);
    });
  }
}

test("the static build carries the exported test runs: data-source note, measured cells, no invented numbers", async ({
  page,
}) => {
  await openView(page, "/proof", /The proof page/);
  const note = page.getByRole("note", { name: "Data source" });
  await expect(note).toBeVisible();
  await expect(note).not.toContainText("Placeholder snapshot");
  const cells = await page.locator("table.forest td.v").allTextContents();
  expect(cells.length).toBeGreaterThan(0);
  expect(cells.some((c) => /\d/.test(c))).toBe(true);
  const text = await page.locator("body").innerText();
  for (const old of ["0.84", "66/66", "13/13"]) expect(text).not.toContain(old);
});

test("reduced motion turns transitions and animations into instant states", async ({
  page,
}) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await openView(page, "/", /Nothing without/);
  const durations = await page.evaluate(() => {
    const step = getComputedStyle(
      document.querySelector(".steps li") as Element,
    );
    const stamp = getComputedStyle(
      document.querySelector(".fn-stamp") as Element,
    );
    return [step.transitionDuration, stamp.animationDuration];
  });
  expect(durations).toEqual(["0s", "0s"]);
});

test("theme toggle switches and is remembered", async ({ page }) => {
  await page.emulateMedia({ colorScheme: "light" });
  await openView(page, "/", /Nothing without/);
  await page.locator(".theme-btn").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
});

test("navigation reaches every view and marks the current one", async ({
  page,
  isMobile,
}) => {
  await openView(page, "/", /Nothing without/);
  for (const v of VIEWS.slice(1)) {
    if (isMobile) await page.getByRole("button", { name: "Menu" }).click();
    const nav = page.getByRole("navigation", { name: "Views" });
    const label: Record<string, string> = {
      "/app": "Workspace",
      "/proof": "Proof",
      "/architecture": "Architecture",
      "/corpus": "Corpus",
    };
    await nav.getByRole("link", { name: label[v.path] }).click();
    await expect(
      page.getByRole("heading", { level: 1, name: v.h1 }),
    ).toBeAttached();
    await expect(page).toHaveURL(new RegExp(`${v.path}$`));
  }
});

test("keyboard path through the workspace", async ({ page, isMobile }) => {
  test.skip(
    isMobile,
    "the phone layout shows one pane at a time; covered by the pane switch test",
  );
  await openView(page, "/app", /Workspace/);
  await page.keyboard.press("Tab");
  await expect(
    page.getByRole("link", { name: "Skip to content" }),
  ).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.locator("main")).toBeFocused();

  const radio = page.getByRole("radio", { name: "Local · Ollama" });
  for (
    let i = 0;
    i < 12 && !(await radio.evaluate((el) => el === document.activeElement));
    i++
  )
    await page.keyboard.press("Tab");
  await expect(radio).toBeFocused();
  const outline = await radio.evaluate(
    (el) => getComputedStyle(el).outlineStyle,
  );
  expect(outline).not.toBe("none");
  await page.keyboard.press("ArrowRight");
  await expect(
    page.getByRole("radio", { name: "Cloud · NVIDIA" }),
  ).toHaveAttribute("aria-checked", "true");
  await expect(page.locator(".ws-top__status")).toContainText("NVIDIA");

  await page.keyboard.press("Tab");
  await expect(page.getByRole("switch", { name: /Thinking/ })).toBeFocused();
  await page.keyboard.press("Space");
  await expect(page.getByRole("switch", { name: /Thinking/ })).toHaveAttribute(
    "aria-checked",
    "true",
  );

  const pipeline = page.getByRole("tab", { name: "Pipeline" });
  await pipeline.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Request" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(page.getByRole("tab", { name: "Request" })).toBeFocused();
});

test("phone: the workspace switches panes", async ({ page, isMobile }) => {
  test.skip(!isMobile, "phone layout only");
  await openView(page, "/app", /Workspace/);
  await page.getByRole("button", { name: "Glass box" }).click();
  await expect(page.getByRole("tab", { name: "Pipeline" })).toBeVisible();
  await page.getByRole("button", { name: "Evidence" }).click();
  await expect(page.getByText(/Point at a footnote number/)).toBeVisible();
});
