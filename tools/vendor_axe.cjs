/* Keep axe's copyright/licence notice in its distributed JavaScript. */
const fs = require('node:fs');
const path = require('node:path');
const root = path.resolve(__dirname, '..');
fs.mkdirSync(path.join(root, 'web/vendor'), { recursive: true });
fs.copyFileSync(require.resolve('axe-core/axe.min.js'), path.join(root, 'web/vendor/axe.min.js'));
fs.copyFileSync(require.resolve('axe-core/LICENSE'), path.join(root, 'web/vendor/axe-LICENSE.txt'));
console.log('Local axe-core copied; no CDN is used by the app.');
