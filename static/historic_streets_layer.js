// Background of maps with dated streets (preset HISTORIC_STREETS_FILE): land, water and the parks,
// special locations' grounds and streets open in the game year, drawn on canvas tiles, so only what is in view is drawn.
// window.setHistoricYear(year) redraws the tiles in place when the year changes: no reload.
window.addHistoricStreets = function(map, data, startYear, options) {
    var TILE = 256, CELL_ZOOM = 14, MAX_LAT_SIN = 0.9999;
    var WATER = '#a9cfe3', LAND = '#f3efe6', EDGE = '#b9b09c', FILL = '#ffffff', PARKS = ['#c5e0ae', '#d5e2c4'], GROUND = '#e3dbe6', RUNWAY = '#b9b3c4', OUTSIDE = '#e4e4e4';
    // Line width in pixels by rank (0 side street .. 3 highway) at zoom 15; doubles about every 1.6 zooms.
    var WIDTHS = [3.2, 4, 5.2, 6];
    var year = startYear, cells = {}, ways = [], labelCache = {};

    // The numbers of a packed text (see pack in generate_nyc_historic_streets.py).
    function unpack(text) {
        var out = [], value = 0, shift = 0;
        for (var i = 0; i < text.length; i++) {
            var c = text.charCodeAt(i);
            c -= c > 92 ? 36 : 35;
            value |= (c & 31) << shift;
            if (c & 32) { shift += 5; continue; }
            out.push(value & 1 ? -((value + 1) >>> 1) : value >>> 1);
            value = shift = 0;
        }
        return out;
    }
    // Points as world pixels at zoom 0 (Web Mercator, 256 px world).
    function decode(flat) {
        if (typeof flat === 'string') flat = unpack(flat);
        var out = new Float64Array(flat.length), lon = 0, lat = 0;
        for (var i = 0; i < flat.length; i += 2) {
            lon += flat[i]; lat += flat[i + 1];
            var s = Math.max(-MAX_LAT_SIN, Math.min(MAX_LAT_SIN, Math.sin(lat * 1e-5 * Math.PI / 180)));
            out[i] = TILE * (lon * 1e-5 / 360 + 0.5);
            out[i + 1] = TILE * (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI));
        }
        return out;
    }
    function boundsOf(p) {
        var b = [Infinity, Infinity, -Infinity, -Infinity];
        for (var i = 0; i < p.length; i += 2) {
            b[0] = Math.min(b[0], p[i]); b[1] = Math.min(b[1], p[i + 1]);
            b[2] = Math.max(b[2], p[i]); b[3] = Math.max(b[3], p[i + 1]);
        }
        return b;
    }
    function areas(list) {
        return list.map(function(rings) { var r = rings.map(decode); return {rings: r, box: boundsOf(r[0])}; });
    }
    var known = boundsOf(decode(data.area));   // outside it there is no data: plain grey, not sea
    var land = areas(data.land), lakes = areas(data.lakes);
    // [name, kind (1 = cemetery), year, rings] and [opens, closes (0 = never), rings or line]
    var parks = areas(data.parks.map(function(p) { return p[3]; }));
    parks.forEach(function(a, i) {
        a.name = data.names[data.parks[i][0]]; a.color = PARKS[data.parks[i][1]]; a.year = data.parks[i][2];
    });
    var grounds = areas(data.grounds.map(function(g) { return g[2]; }));
    grounds.forEach(function(a, i) { a.year = data.grounds[i][0]; a.closes = data.grounds[i][1]; });
    var runways = data.runways.map(function(r) {
        var p = decode(r[2]);
        return {year: r[0], closes: r[1], pts: p, box: boundsOf(p)};
    });
    // On a map with very many streets the lighter ones are left out when zoomed out: a grey blur, and slow.
    function lightest(zoom) { return ways.length < 100000 || zoom >= 13 ? 0 : zoom >= 11 ? 1 : 2; }
    function open(item) { return item.year <= year && !(item.closes && item.closes <= year); }
    var cellScale = Math.pow(2, CELL_ZOOM) / TILE, READY_YEARS = 5, waiting = [], readyTo = -Infinity;
    data.streets.forEach(function(s, id) { waiting.push(id); });
    // Streets are unpacked a few years before they open: in the early years most have not.
    function prepare() {
        if (year <= readyTo) return;
        readyTo = year + READY_YEARS;
        waiting = waiting.filter(function(id) {
            if (data.streets[id][2] > readyTo) return true;
            addStreet(data.streets[id], id);
            data.streets[id] = null;
            return false;
        });
    }
    function addStreet(s, id) {
        var p = decode(s[3]), b = boundsOf(p);
        ways[id] = {name: data.names[s[0]], rank: s[1], year: s[2], pts: p, box: b};
        for (var x = Math.floor(b[0] * cellScale); x <= Math.floor(b[2] * cellScale); x++) {
            for (var y = Math.floor(b[1] * cellScale); y <= Math.floor(b[3] * cellScale); y++) {
                (cells[x + ':' + y] = cells[x + ':' + y] || []).push(id);
            }
        }
    }
    prepare();

    function touches(b, v) { return b[0] <= v[2] && b[2] >= v[0] && b[1] <= v[3] && b[3] >= v[1]; }
    function waysIn(v) {
        var x0 = Math.floor(v[0] * cellScale), x1 = Math.floor(v[2] * cellScale);
        var y0 = Math.floor(v[1] * cellScale), y1 = Math.floor(v[3] * cellScale);
        if ((x1 - x0 + 1) * (y1 - y0 + 1) > 1024) return ways.filter(function(w) { return touches(w.box, v); });
        var found = {}, ids = [];
        for (var x = x0; x <= x1; x++) for (var y = y0; y <= y1; y++) {
            (cells[x + ':' + y] || []).forEach(function(id) { if (!found[id]) { found[id] = true; ids.push(id); } });
        }
        ids.sort(function(a, b) { return a - b; });   // data order: side streets first, highways on top
        return ids.map(function(id) { return ways[id]; }).filter(function(w) { return touches(w.box, v); });
    }
    function trace(ctx, p, k, ox, oy) {
        ctx.moveTo(p[0] * k - ox, p[1] * k - oy);
        for (var i = 2; i < p.length; i += 2) ctx.lineTo(p[i] * k - ox, p[i + 1] * k - oy);
    }
    // An area's outline without the points that cannot matter in this tile: the ones between points
    // on the same outer side of it, and those less than half a pixel from the last.
    function traceRing(ctx, p, v, k, ox, oy) {
        function side(i) { return (p[i] < v[0] ? 1 : p[i] > v[2] ? 2 : 0) | (p[i + 1] < v[1] ? 4 : p[i + 1] > v[3] ? 8 : 0); }
        var near = 0.5 / k, x = p[0], y = p[1], kept = side(0), here = p.length > 2 ? side(2) : 0;
        ctx.moveTo(x * k - ox, y * k - oy);
        for (var i = 2; i < p.length; i += 2) {
            var next = i + 2 < p.length ? side(i + 2) : 0;
            if (!(kept & here & next) && !(Math.abs(p[i] - x) < near && Math.abs(p[i + 1] - y) < near)) {
                x = p[i]; y = p[i + 1]; kept = here;
                ctx.lineTo(x * k - ox, y * k - oy);
            }
            here = next;
        }
    }
    function fillAreas(ctx, list, color, v, k, ox, oy) {
        ctx.fillStyle = color;
        list.forEach(function(a) {
            if (!touches(a.box, v)) return;
            ctx.beginPath();
            a.rings.forEach(function(r) { traceRing(ctx, r, v, k, ox, oy); ctx.closePath(); });
            ctx.fill('evenodd');
        });
    }
    function widthOf(rank, zoom) { return Math.max(rank ? 1 : 0.7, WIDTHS[rank] * Math.pow(2, (zoom - 15) / 1.6)); }

    // Street and park names, placed once per zoom and year for each block of tiles, the first time
    // one of its tiles is drawn. A name stays inside its block, so all its tiles agree about it.
    var LABEL_TILES = 6, measure = document.createElement('canvas').getContext('2d'), widths = {};
    function textWidth(text, size) {
        var key = size + text;
        if (widths[key] === undefined) { measure.font = size + 'px sans-serif'; widths[key] = measure.measureText(text).width; }
        return widths[key];
    }
    function longest(w) {                    // where a street's name goes: its longest straight piece
        if (w.at === undefined) {
            var best = 0, at = 0, p = w.pts;
            for (var i = 0; i + 3 < p.length; i += 2) {
                var d = Math.hypot(p[i + 2] - p[i], p[i + 3] - p[i + 1]);
                if (d > best) { best = d; at = i; }
            }
            w.best = best; w.at = at;
        }
        return w.best;
    }
    function labelsAt(coords) {
        var zoom = coords.z, side = LABEL_TILES * TILE;
        if (labelCache.zoom !== zoom || labelCache.year !== year) labelCache = {zoom: zoom, year: year, blocks: {}};
        var bx = Math.floor(coords.x / LABEL_TILES), by = Math.floor(coords.y / LABEL_TILES), block = bx + ':' + by;
        if (labelCache.blocks[block]) return labelCache.blocks[block];
        var k = Math.pow(2, zoom), taken = {}, list = labelCache.blocks[block] = [], used = {};
        var size = zoom >= 17 ? 12 : 10, left = bx * side, top = by * side;
        function place(name, text, x, y, a, color) {   // false if it would meet another or the block's edge
            var spots = [], c = Math.cos(a), s = Math.sin(a), reach = text / 2 + 4;
            var dx = Math.abs(reach * c) + 7, dy = Math.abs(reach * s) + 7;
            if (x - dx < left || y - dy < top || x + dx > left + side || y + dy > top + side) return false;
            for (var t = -text / 2; t <= text / 2 + 7; t += 14) {
                var spot = Math.floor((x + t * c) / 16) + ':' + Math.floor((y + t * s) / 16);
                if (taken[spot]) return false;
                spots.push(spot);
            }
            spots.forEach(function(spot) { taken[spot] = true; });
            list.push({text: name, x: x, y: y, angle: a, half: reach, size: size, color: color});
            return true;
        }
        var area = [left / k, top / k, (left + side) / k, (top + side) / k];
        parks.forEach(function(a) {          // largest first; the name goes in the middle of the park
            if (!a.name || !open(a) || !touches(a.box, area)) return;
            var text = textWidth(a.name, size);
            if ((a.box[2] - a.box[0]) * k >= text) {
                place(a.name, text, (a.box[0] + a.box[2]) / 2 * k, (a.box[1] + a.box[3]) / 2 * k, 0, '#4c7a35');
            }
        });
        var near = zoom >= 15 ? waysIn(area) : [];
        for (var n = near.length - 1; n >= 0; n--) {
            var w = near[n], p = w.pts;
            if (!w.name || w.year > year) continue;
            var length = longest(w) * k, at = w.at;
            var x = (p[at] + p[at + 2]) / 2 * k, y = (p[at + 1] + p[at + 3]) / 2 * k;
            if (length < 12 || x < left || y < top || x > left + side || y > top + side) continue;
            // one label per name in each 500 px square
            var key = w.name + '|' + Math.floor(x / 500) + '|' + Math.floor(y / 500);
            if (used[key]) continue;
            var text = textWidth(w.name, size);
            if (length < text * 0.8) continue;
            var a = Math.atan2(p[at + 3] - p[at + 1], p[at + 2] - p[at]);
            if (a > Math.PI / 2) a -= Math.PI; else if (a < -Math.PI / 2) a += Math.PI;
            if (place(w.name, text, x, y, a)) used[key] = true;
        }
        return list;
    }

    function paint(canvas, coords) {
        var ratio = window.devicePixelRatio || 1, zoom = coords.z, k = Math.pow(2, zoom);
        var ox = coords.x * TILE, oy = coords.y * TILE, ctx = canvas.getContext('2d');
        var pad = 12, v = [(ox - pad) / k, (oy - pad) / k, (ox + TILE + pad) / k, (oy + TILE + pad) / k];
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        ctx.fillStyle = OUTSIDE; ctx.fillRect(0, 0, TILE, TILE);
        ctx.fillStyle = WATER;
        ctx.fillRect(known[0] * k - ox, known[1] * k - oy, (known[2] - known[0]) * k, (known[3] - known[1]) * k);
        fillAreas(ctx, land, LAND, v, k, ox, oy);
        PARKS.forEach(function(color) {
            fillAreas(ctx, parks.filter(function(a) { return a.color === color && open(a); }), color, v, k, ox, oy);
        });
        fillAreas(ctx, grounds.filter(open), GROUND, v, k, ox, oy);
        fillAreas(ctx, lakes, WATER, v, k, ox, oy);
        ctx.beginPath();
        runways.forEach(function(r) { if (open(r) && touches(r.box, v)) trace(ctx, r.pts, k, ox, oy); });
        ctx.strokeStyle = RUNWAY; ctx.lineWidth = Math.max(1.5, 6 * Math.pow(2, zoom - 14)); ctx.stroke();
        ctx.lineCap = ctx.lineJoin = 'round';
        var least = lightest(zoom);
        var shown = waysIn(v).filter(function(w) { return w.year <= year && w.rank >= least; });
        function stroke(list, color, extra) {
            for (var rank = 0; rank < 4; rank++) {
                ctx.beginPath();
                list.forEach(function(w) { if (w.rank === rank) trace(ctx, w.pts, k, ox, oy); });
                ctx.strokeStyle = color; ctx.lineWidth = widthOf(rank, zoom) + extra; ctx.stroke();
            }
        }
        stroke(shown, EDGE, zoom >= 14 ? 1.5 : 0);
        if (zoom >= 14) stroke(shown, FILL, 0);
        if (zoom < 13) return;
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        labelsAt(coords).forEach(function(l) {
            var x = l.x - ox, y = l.y - oy;
            if (x < -l.half || y < -l.half || x > TILE + l.half || y > TILE + l.half) return;
            ctx.save();
            ctx.translate(x, y); ctx.rotate(l.angle);
            ctx.font = l.size + 'px sans-serif';
            ctx.strokeStyle = 'rgba(255,255,255,0.9)'; ctx.lineWidth = 3; ctx.strokeText(l.text, 0, 0);
            ctx.fillStyle = l.color || '#555048'; ctx.fillText(l.text, 0, 0);
            ctx.restore();
        });
    }

    // Tiles are painted a few at a time, so the map keeps answering the mouse meanwhile.
    var PAINT_MS = 12, queue = [], painting = false;
    function paintSome() {
        var until = performance.now() + PAINT_MS;
        while (queue.length && performance.now() < until) {
            var job = queue.shift();
            if (job.canvas.leftTheMap) continue;
            try { paint(job.canvas, job.coords); } finally { if (job.done) job.done(null, job.canvas); }
        }
        painting = queue.length > 0;
        if (painting) setTimeout(paintSome, 0);
    }
    function paintLater(job) {
        queue.push(job);
        if (!painting) { painting = true; setTimeout(paintSome, 0); }
    }
    var Layer = L.GridLayer.extend({
        createTile: function(coords, done) {
            var canvas = document.createElement('canvas'), ratio = window.devicePixelRatio || 1;
            canvas.width = canvas.height = TILE * ratio;
            paintLater({canvas: canvas, coords: coords, done: done});
            return canvas;
        }
    });
    var layer = new Layer({
        tileSize: TILE, minZoom: options.minZoom, maxZoom: options.maxZoom, keepBuffer: 2,
        attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    });
    layer.on('tileunload', function(e) { e.tile.leftTheMap = true; });
    layer.addTo(map);
    var note = L.control({position: 'topright'});
    note.onAdd = function() { this._box = L.DomUtil.create('div', 'map-key'); return this._box; };
    note.addTo(map);
    function showYear() { note._box.textContent = 'Streets in ' + year + ' (dates estimated)'; }
    window.setHistoricYear = function(newYear) {
        if (newYear === year) return;
        year = newYear;
        prepare();
        showYear();
        Object.keys(layer._tiles).forEach(function(key) {
            paintLater({canvas: layer._tiles[key].el, coords: layer._tiles[key].coords});
        });
    };
    showYear();
    return layer;
};
