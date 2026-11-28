import fs from 'node:fs';
import {geoArea} from 'd3-geo';
const HEMI = 2 * Math.PI;
for (const f of process.argv.slice(2)) {
  const fc = JSON.parse(fs.readFileSync(f, 'utf8'));
  let max = 0, bad = 0, maxName = '';
  for (const ft of fc.features) {
    const a = geoArea(ft);
    if (a > max) { max = a; maxName = JSON.stringify(ft.properties); }
    if (!(a < HEMI)) bad++;
  }
  console.log(`${f}: features=${fc.features.length} maxArea(sr)=${max.toExponential(3)} ${maxName} notSmallerThanHemisphere=${bad}`);
}
