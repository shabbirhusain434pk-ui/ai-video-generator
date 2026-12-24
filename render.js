const puppeteer = require('puppeteer');
const fs = require('fs');
const { execSync } = require('child_process');

(async () => {
  const browser = await puppeteer.launch({
    args: ['--no-sandbox', '--disable-setuid-sandbox']
  });
  const page = await browser.newPage();

  const html = fs.readFileSync('animation.html', 'utf8');

  // Inject a safe background color to prevent black gaps
  const patchedHtml = html.replace(
    '</style>',
    'html, body { background: #87CEEB !important; } canvas { background: transparent; }</style>'
  );

  await page.setContent(patchedHtml, { waitUntil: 'domcontentloaded' });

  // Native sleep instead of removed page.waitForTimeout
  await new Promise(resolve => setTimeout(resolve, 1500));

  const config = await page.evaluate(() => {
    return {
      duration: window.VIDEO_DURATION || 30,
      fps: window.VIDEO_FPS || 30,
      width: window.VIDEO_WIDTH || 1280,
      height: window.VIDEO_HEIGHT || 720
    };
  });

  const fps = Math.min(config.fps, 60);
  const duration = Math.min(config.duration, 300);
  const width = config.width;
  const height = config.height;
  const totalFrames = Math.round(fps * duration);

  await page.setViewport({ width, height });

  console.log(`Rendering ${duration}s video at ${fps}fps (${totalFrames} frames), ${width}x${height}...`);

  if (fs.existsSync('frames')) {
    fs.rmSync('frames', { recursive: true, force: true });
  }
  fs.mkdirSync('frames', { recursive: true });

  const hasFunction = await page.evaluate(() => typeof window.setAnimationTime === 'function');
  if (!hasFunction) {
    console.log('WARNING: window.setAnimationTime is not defined in the HTML!');
  }

  for (let i = 0; i < totalFrames; i++) {
    const percent = (i / totalFrames) * 100;

    await page.evaluate((p) => {
      if (window.setAnimationTime) {
        window.setAnimationTime(p);
      } else {
        document.documentElement.style.setProperty('--progress', p + '%');
      }
    }, percent);

    await page.evaluate(() => new Promise(r => requestAnimationFrame(r)));

    await page.screenshot({
      path: `frames/frame_${String(i).padStart(5, '0')}.png`
    });

    if (i % 100 === 0) {
      console.log(`Frame ${i}/${totalFrames} done`);
    }
  }

  await browser.close();

  execSync(
    `ffmpeg -y -framerate ${fps} -i frames/frame_%05d.png -c:v libx264 -pix_fmt yuv420p -preset fast -crf 23 output.mp4`
  );

  console.log('Video rendered successfully: output.mp4');
})();
