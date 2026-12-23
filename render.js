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

  // HTML سے duration اور fps پڑھیں (ڈیفالٹ: 30 سیکنڈ، 30 fps)
  const config = await page.evaluate(() => {
    return {
      duration: window.VIDEO_DURATION || 30,
      fps: window.VIDEO_FPS || 30
    };
  });

  const fps = Math.min(config.fps, 60); // زیادہ سے زیادہ 60 fps
  const duration = Math.min(config.duration, 300); // زیادہ سے زیادہ 300 سیکنڈ (5 منٹ)
  const totalFrames = Math.round(fps * duration);

  console.log(`Rendering ${duration}s video at ${fps}fps (${totalFrames} frames)...`);

  if (fs.existsSync('frames')) {
    fs.rmSync('frames', { recursive: true, force: true });
  }
  fs.mkdirSync('frames', { recursive: true });

  for (let i = 0; i < totalFrames; i++) {
    const percent = (i / totalFrames) * 100;

    await page.evaluate((p) => {
      if (window.setAnimationTime) {
        window.setAnimationTime(p);
      } else {
        document.documentElement.style.setProperty('--progress', p + '%');
      }
    }, percent);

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
