const puppeteer = require("puppeteer-core");
const path = require("path");

const [,, htmlPath, outPath] = process.argv;

(async () => {
  const browser = await puppeteer.launch({
    executablePath: "/usr/bin/google-chrome-stable",
    headless: "new",
    args: ["--no-sandbox"],
  });
  const page = await browser.newPage();
  page.on("pageerror", e => console.error("pageerror:", e.message));

  await page.evaluateOnNewDocument(() => {
    window.PagedConfig = {
      auto: true,
      after: (flow) => { window.__pagedDone = true; window.__pagedPages = flow && flow.pages ? flow.pages.length : null; },
    };
  });

  await page.goto("file://" + path.resolve(htmlPath), { waitUntil: "load" });
  // Loaded from jsdelivr at render time (network, not file://-relative), so no
  // local-server / CORS workaround is needed — all our own CSS is inlined already.
  await page.addScriptTag({ url: "https://cdn.jsdelivr.net/npm/pagedjs@0.4.3/dist/paged.polyfill.js" });
  await page.waitForFunction(() => window.__pagedDone === true, { timeout: 60000 });

  await page.pdf({ path: outPath, printBackground: true, preferCSSPageSize: true });
  await browser.close();
  console.log("wrote", outPath);
})().catch(e => { console.error(e); process.exit(1); });
