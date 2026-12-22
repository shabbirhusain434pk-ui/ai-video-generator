const puppeteer = require('puppeteer');
const fs = require('fs');
const { execSync } = require('child_process');

(async () => {
  const browser = await puppeteer.launch({
    args: ['--no-sandbox', '--disable-setuid-sandbox']
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 1280, height: 720 });

  const html = fs.readFileSync('animation.html', 'utf8');
  await page.setContent(html, { waitUntil: 'networkidle0' });

  fs.mkdirSync('frames', { recursive: true });
  const fps = 60;
  const duration = 30;
  const totalFrames = fps * duration;

  for (let i = 0; i < totalFrames; i++) {
    const t = (i / totalFrames) * 100;
    await page.evaluate((percent) => {
      if (window.setAnimationTime) {
        window.setAnimationTime(percent);
      } else {
        document.documentElement.style.setProperty('--progress', percent + '%');
      }
    }, t);
    await page.screenshot({ path: `frames/frame_${String(i).padStart(4, '0')}.png` });
  }

  await browser.close();
  execSync('ffmpeg -y -framerate 60 -i frames/frame_%04d.png -c:v libx264 -pix_fmt yuv420p output.mp4');
  console.log('Video rendered successfully: output.mp4');
})();
