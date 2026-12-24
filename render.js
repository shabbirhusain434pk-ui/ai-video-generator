const puppeteer = require('puppeteer');
const fs = require('fs');
const { execSync } = require('child_process');

(async () => {
  const browser = await puppeteer.launch({
    args: ['--no-sandbox', '--disable-setuid-sandbox']
  });
  const page = await browser.newPage();

  const html = fs.readFileSync('animation.html', 'utf8');

  // Wait for DOM only (not networkidle0) to avoid timeouts
  await page.setContent(html, { waitUntil: 'domcontentloaded' });

  // Give the page a moment to initialize scripts
  await page.waitForTimeout(1500);

  // Read config from the HTML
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

  // Ensure setAnimationTime exists; if not, log a warning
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

    // Small wait to allow canvas to paint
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
