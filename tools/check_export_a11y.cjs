/* Browser audit of actual exported HTML. Reports findings, never claims WCAG conformance. */
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');
async function audit(browser, file) {
  const page = await browser.newPage();
  try {
    await page.goto(pathToFileURL(path.resolve(file)).href);
    await page.addScriptTag({path: require.resolve('axe-core/axe.min.js')});
    const report = await page.evaluate(async () => {
      const result = await axe.run(document, {runOnly: {type:'tag', values:['wcag2a','wcag2aa','wcag21aa']}});
      return {violations:result.violations.map(v=>({id:v.id, impact:v.impact, description:v.description, nodes:v.nodes.map(n=>n.target)})), incomplete:result.incomplete.map(v=>v.id), positiveTabindex: [...document.querySelectorAll('[tabindex]')].filter(n=>n.tabIndex>0).length};
    });
    // A mechanical tab tour identifies basic dead ends; logical order and full
    // interaction operability still require educator/keyboard-user review.
    report.focusTour = [];
    for (let i=0;i<12;i++) {
      await page.keyboard.press('Tab');
      report.focusTour.push(await page.evaluate(()=>({tag:document.activeElement.tagName, id:document.activeElement.id})));
    }
    return report;
  } finally {await page.close();}
}
(async()=>{
  const browser = await chromium.launch({headless:true});
  try {
    if(process.argv.includes('--self-test')) {
      const page = await browser.newPage();
      await page.setContent('<html lang="en"><title>Audit fixture</title><body><main><h1>Test</h1><img src="missing.png"><button></button></main></body></html>');
      await page.addScriptTag({path:require.resolve('axe-core/axe.min.js')});
      const ids=await page.evaluate(async()=> (await axe.run()).violations.map(v=>v.id));
      if(!ids.includes('image-alt') || !ids.includes('button-name'))throw Error('Accessibility engine missed fixture failures');
      console.log('axe browser self-test passed');
    } else {
      const file=process.argv[2];if(!file)throw Error('Usage: node tools/check_export_a11y.cjs path/to/index.html');
      console.log(JSON.stringify(await audit(browser,file),null,2));
    }
  } finally {await browser.close();}
})().catch(e=>{console.error(e.message);process.exitCode=1;});
