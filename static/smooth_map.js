// Smoother map movement, on top of Leaflet: a wheel zoom that glides to where it goes, and one layer for very many dots.
(function() {
    // Wheel zoom. Leaflet waits for the wheel to rest and then jumps a whole level at a time. Here the map follows
    // the wheel frame by frame, about the place under the mouse, and comes to rest on a whole level. Tiles for
    // the new level are drawn once it has: until then the ones there are stretched.
    var GLIDE_MS = 75, LEVELS_PER_NOTCH = 1, REST_MS = 120;
    L.Map.ScrollWheelZoom.include({
        _onWheelScroll: function(e) {
            L.DomEvent.stop(e);
            var map = this._map, now = performance.now();
            if (map._animatingZoom) return;      // (a zoom button's own animation)
            // (a notch is 120 in wheelDelta, whatever deltaY it is set to scroll; a touchpad gives small parts of one)
            var notches = (e.deltaY > 0 ? -1 : 1) * Math.abs(e.wheelDeltaY || e.deltaY) / 120;
            if (!notches) return;
            if (!this._gliding) {
                map._stop();                     // (the end of a drag still sliding)
                this._goal = map.getZoom();
            }
            this._towards = notches;
            this._goal = Math.max(map.getMinZoom(), Math.min(map.getMaxZoom(), this._goal + notches * LEVELS_PER_NOTCH));
            this._lastWheel = now;
            this._mouse = map.mouseEventToContainerPoint(e);
            this._place = map.containerPointToLatLng(this._mouse);
            if (this._gliding || Math.abs(this._goal - map.getZoom()) < 0.001) return;
            this._gliding = true;
            this._lastFrame = now;
            map._moveStart(true, false);
            map.getContainer().addEventListener('mousedown', this._arrive = this._end.bind(this), true);
            this._at = map.getZoom();
            this._frame = requestAnimationFrame(this._glide.bind(this));
        },
        _centerFor: function(zoom) {             // so that the place under the mouse stays there
            var map = this._map, off = this._mouse.subtract(map.getSize().divideBy(2));
            return map._limitCenter(map.unproject(map.project(this._place, zoom).subtract(off), zoom), zoom, map.options.maxBounds);
        },
        _glide: function() {
            var map = this._map, now = performance.now();
            if (!this._gliding) return;
            if (map.getZoom() !== this._at) { this._stopGliding(); return; }      // (something else moved the map)
            if (now - this._lastWheel > REST_MS && this._goal % 1) {
                this._goal = this._towards > 0 ? Math.ceil(this._goal) : Math.floor(this._goal);
            }
            var left = (this._goal - this._at) * Math.exp(-Math.min(50, now - this._lastFrame) / GLIDE_MS);
            this._lastFrame = now;
            if (Math.abs(left) < 0.01 && !(this._goal % 1)) { this._end(); return; }
            map._move(this._centerFor(this._goal - left), this._goal - left, {pinch: true, round: false});
            this._at = map.getZoom();
            this._frame = requestAnimationFrame(this._glide.bind(this));
        },
        _end: function() {                       // at rest on a whole level: now everything is drawn for it
            if (!this._gliding) return;
            var map = this._map, goal = Math.max(map.getMinZoom(), Math.min(map.getMaxZoom(), Math.round(this._goal)));
            this._stopGliding();
            if (map.getZoom() === goal) map._zoom = goal - 0.0001;      // (so that Leaflet sees it change)
            map._move(this._centerFor(goal), goal);
            map._moveEnd(true);
        },
        _stopGliding: function() {
            this._gliding = false;
            cancelAnimationFrame(this._frame);
            this._map.getContainer().removeEventListener('mousedown', this._arrive, true);
        },
        removeHooks: function() {
            if (this._gliding) this._end();
            L.DomEvent.off(this._map._container, 'wheel', this._onWheelScroll, this);
        }
    });

    // Dots on one canvas. As a layer each, tens of thousands of them stop the map for half a second at every zoom.
    // Dots are {lat, lon, color, radius}; after changing them call redraw().
    L.DotCloud = L.Renderer.extend({
        options: {padding: 0.2},
        initialize: function(options) {
            L.Renderer.prototype.initialize.call(this, options);
            this._dots = [];
            this._stamps = {};
        },
        add: function(dot) {
            var at = L.CRS.EPSG3857.latLngToPoint(L.latLng(dot.lat, dot.lon), 0);
            dot._x = at.x; dot._y = at.y;
            this._dots.push(dot);
            this.redraw();
            return dot;
        },
        redraw: function() {
            if (this._map && !this._waiting) {
                this._waiting = requestAnimationFrame(function() { this._waiting = 0; if (this._map) this._start(false); }.bind(this));
            }
        },
        onRemove: function() {
            this._job = null;
            cancelAnimationFrame(this._waiting); this._waiting = 0;
            L.Renderer.prototype.onRemove.call(this);
        },
        _initContainer: function() {
            this._container = document.createElement('canvas');
            this._container.style.pointerEvents = 'none';
        },
        _reset: function() {
            this._start(true);
        },
        _update: function() {
            if (!(this._map._animatingZoom && this._bounds)) this._start(!this._bounds);
        },
        // Draws the dots for the view as it is now: at once, or a few milliseconds at a time, with the last
        // picture staying on the map (moved and stretched as the map is) until the new one is whole.
        _start: function(atOnce) {
            var map = this._map, size = map.getSize(), pad = this.options.padding;
            var least = map.containerPointToLayerPoint(size.multiplyBy(-pad)).round();
            var job = this._job = {
                bounds: L.bounds(least, least.add(size.multiplyBy(1 + 2 * pad)).round()), center: map.getCenter(), zoom: map.getZoom(),
                ratio: window.devicePixelRatio || 1, next: 0, list: []
            };
            var box = job.bounds.getSize(), origin = map.getPixelOrigin();
            job.w = Math.round(box.x * job.ratio); job.h = Math.round(box.y * job.ratio);
            job.ox = origin.x + least.x; job.oy = origin.y + least.y;
            if (!job.w || !job.h) return;
            job.picture = this._container.getContext('2d').createImageData(job.w, job.h);
            job.used = new Uint8Array(job.w * job.h);
            if (this._stampRatio !== job.ratio) { this._stamps = {}; this._stampRatio = job.ratio; }
            if (atOnce) { this._paint(job, Infinity); this._show(job); } else this._goOn(job);
        },
        _goOn: function(job) {
            setTimeout(function() {
                if (this._job !== job) return;                               // (the map has moved on)
                if (this._map._animatingZoom || !this._paint(job, performance.now() + 6)) this._goOn(job);
                else this._show(job);
            }.bind(this), 0);
        },
        _show: function(job) {
            var canvas = this._container, size = job.bounds.getSize();
            this._job = null;
            this._bounds = job.bounds; this._center = job.center; this._zoom = job.zoom;
            canvas.width = job.w; canvas.height = job.h;
            canvas.style.width = size.x + 'px'; canvas.style.height = size.y + 'px';
            canvas.getContext('2d').putImageData(job.picture, 0, 0);
            this._updateTransform(this._map.getCenter(), this._map.getZoom());
        },
        _stamp: function(dot) {                  // such a dot's pixels: [x, y, red, green, blue, opacity, ...]
            var key = dot.color + dot.radius, stamp = this._stamps[key];
            if (stamp) return stamp;
            var half = dot.radius + 2, ratio = this._stampRatio, side = Math.ceil(2 * half * ratio), ctx = document.createElement('canvas').getContext('2d');
            ctx.canvas.width = ctx.canvas.height = side;
            ctx.scale(ratio, ratio);
            ctx.beginPath(); ctx.arc(half, half, dot.radius, 0, Math.PI * 2);
            ctx.globalAlpha = 0.6; ctx.fillStyle = dot.color; ctx.fill();
            ctx.globalAlpha = 0.8; ctx.strokeStyle = '#000'; ctx.lineWidth = 1; ctx.stroke();
            var px = ctx.getImageData(0, 0, side, side).data, shift = Math.round(half * ratio);
            stamp = this._stamps[key] = [];
            for (var i = 0; i < px.length; i += 4) {
                var a = px[i + 3] / 255, n = i / 4;
                if (a) stamp.push(n % side - shift, Math.floor(n / side) - shift, px[i] * a, px[i + 1] * a, px[i + 2] * a, a);
            }
            return stamp;
        },
        // Goes on with a picture; true when it is whole. The pixels are worked out here and put on the canvas
        // together: a call to it for every dot takes much longer.
        _paint: function(job, until) {
            var px = job.picture.data, used = job.used, list = job.list, w = job.w, h = job.h, ratio = job.ratio;
            var k = Math.pow(2, job.zoom), edge = 9 * ratio, dots = this._dots;
            while (job.next < dots.length) {
                if (!(job.next % 250) && job.next !== job.from && performance.now() > until) { job.from = job.next; return false; }
                var d = dots[job.next++];
                if (d.hidden) continue;
                var x = Math.round((Math.round(d._x * k) - job.ox) * ratio), y = Math.round((Math.round(d._y * k) - job.oy) * ratio);
                if (x < -edge || y < -edge || x > w + edge || y > h + edge) continue;
                var stamp = this._stamp(d);
                for (var s = 0; s < stamp.length; s += 6) {
                    var u = x + stamp[s], v = y + stamp[s + 1];
                    if (u < 0 || v < 0 || u >= w || v >= h) continue;
                    var at = v * w + u, p = at * 4, through = 1 - stamp[s + 5];
                    if (!used[at]) { used[at] = 1; list.push(at); }
                    // (colours times their opacity, until the end)
                    px[p] = px[p] * through + stamp[s + 2]; px[p + 1] = px[p + 1] * through + stamp[s + 3];
                    px[p + 2] = px[p + 2] * through + stamp[s + 4]; px[p + 3] = px[p + 3] * through + 255 * stamp[s + 5];
                }
            }
            for (var n = 0; n < list.length; n++) {
                var q = list[n] * 4, back = 255 / px[q + 3];
                px[q] *= back; px[q + 1] *= back; px[q + 2] *= back;
            }
            return true;
        }
    });
})();
