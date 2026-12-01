import fs from 'node:fs';
import {geoArea} from 'd3-geo';
const fc = JSON.parse(fs.readFileSync('../../site/data/koto/ward.geojson','utf8'));
const f = fc.features[0];
const rev = {type:'Feature',properties:{},geometry:{type:f.geometry.type,coordinates:f.geometry.coordinates.map(p=>p.map(r=>[...r].reverse()))}};
console.log('正しい向き', geoArea(f).toExponential(3), '/ 逆向き', geoArea(rev).toFixed(4), '(半球=', (2*Math.PI).toFixed(4), ')');
