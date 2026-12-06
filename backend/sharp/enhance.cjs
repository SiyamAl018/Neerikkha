const sharp = require('sharp');
sharp.cache(false);
sharp.concurrency(1);
async function main() {
  const [input, output] = process.argv.slice(2);
  if (!input || !output) throw new Error('missing paths');
  await sharp(input, { limitInputPixels: 40000000 })
    .autoOrient().flatten({ background: '#ffffff' }).greyscale()
    .normalise({ lower: 1, upper: 99 }).median(3).sharpen({ sigma: 0.7 })
    .png().toFile(output);
}
main().catch(() => { process.stderr.write('image_enhancement_failed\n'); process.exit(1); });
