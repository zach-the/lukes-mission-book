const puppeteer = require("puppeteer-core");
const path = require("path");

const [,, htmlPath, outPath] = process.argv;

(async () => {
  const browser = await puppeteer.launch({
    executablePath: "/usr/bin/google-chrome-stable",
    headless: "new",
    args: ["--no-sandbox", "--allow-file-access-from-files"],
  });
  const page = await browser.newPage();
  await page.goto("file://" + path.resolve(htmlPath), { waitUntil: "load" });
  await page.pdf({ path: outPath, printBackground: true, preferCSSPageSize: true });
  await browser.close();
  console.log("wrote", outPath);
})().catch(e => { console.error(e); process.exit(1); });
