// Run with Node and Playwright Chromium. Canvas streams keep the test offline.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

(async () => {
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage();
    for (const [width, height, card] of [[1280, 900, 740], [360, 700, 300]]) {
      await page.setViewportSize({width, height});
      await page.setContent('<article class="clip-card"><video controls muted autoplay playsinline></video></article>');
      await page.addStyleTag({path: "chomp/studio/static/studio.css"});
      const video = page.locator("video");
      await page.locator("article").evaluate((el, w) => el.style.width = w + "px", card);
      for (const [w, h] of [[9, 16], [16, 9]]) {
        await video.evaluate(async (el, [w,h]) => {
          const canvas = document.createElement("canvas");
          canvas.width = w * 20;
          canvas.height = h * 20;
          canvas.getContext("2d").fillRect(0, 0, canvas.width, canvas.height);
          el.srcObject = canvas.captureStream(1);
          await el.play();
        }, [w, h]);
        const box = await video.boundingBox();
        assert.ok(box.width <= card && box.width >= card - 3);
        assert.ok(Math.abs(box.height - Math.min(box.width * h / w, height * .68, 640)) < 1);
        assert.equal(await video.evaluate(el => getComputedStyle(el).objectFit), "contain");
      }
    }
  } finally {
    await browser.close();
  }
})();
