/* Bản thiết kế A/B/C: chọn bản, đặt chùm lá thật (ảnh CC0, ambientCG) ở góc khung chat,
   rê chuột lại gần thì tán lá xoè nhẹ ra. Không có data-theme thì không làm gì. */
(function () {
    const BASE = "resource/decor/";
    // Kích thước gốc (rộng, cao) của từng lá đã tách nền; lá dựng đứng, cuống ở giữa mép dưới
    const LEAF = {
        "leaf-long-1": [241, 560], "leaf-long-2": [223, 560], "leaf-long-3": [230, 560], "leaf-long-4": [245, 560],
        "leaf-heart-1": [293, 560], "leaf-heart-2": [307, 560], "leaf-heart-3": [359, 560],
        "leaf-heart-4": [301, 560], "leaf-heart-5": [288, 560], "leaf-heart-6": [316, 560],
    };
    // Chùm lá: neo theo góc phần tử (at = tỉ lệ x,y trong khung; off = lệch px); lá = [ảnh, góc (0 = hướng lên, dương = theo chiều kim đồng hồ), cao px]
    // Chùm lá đặt ở góc trên-phải (vươn lên khoảng trống của thanh trên cùng, giữa tên và các nút)
    // và mép trái phía dưới khung chat (vươn vào khoảng trống dưới cột tài trợ), chỉ đè nhẹ mép khung, không che banner.
    const LAYOUTS = {
        a: [
            { target: ".chat-panel", at: [1, 0], off: [-34, 10], leaves: [["leaf-long-2", -34, 118], ["leaf-heart-2", -4, 138], ["leaf-long-3", 26, 128], ["leaf-heart-6", 54, 104]] },
            { target: ".chat-panel", at: [0, 0.9], off: [16, 0], leaves: [["leaf-heart-1", -128, 116], ["leaf-heart-3", -98, 132], ["leaf-long-4", -68, 112]] },
        ],
        b: [
            { target: ".chat-panel", at: [1, 0], off: [-30, 12], leaves: [["leaf-long-1", -30, 112], ["leaf-long-3", -2, 140], ["leaf-long-4", 28, 124], ["leaf-long-2", 56, 100]] },
            { target: ".chat-panel", at: [0, 0.9], off: [14, 0], leaves: [["leaf-long-2", -130, 112], ["leaf-long-3", -100, 130], ["leaf-long-1", -70, 104]] },
        ],
        c: [
            { target: ".chat-panel", at: [1, 0], off: [-38, 12], leaves: [["leaf-heart-5", -40, 128], ["leaf-heart-4", -10, 154], ["leaf-long-4", 20, 138], ["leaf-heart-3", 50, 124], ["leaf-heart-2", 78, 100]] },
            { target: ".chat-panel", at: [0, 0.88], off: [18, 0], leaves: [["leaf-heart-1", -140, 124], ["leaf-heart-6", -110, 146], ["leaf-long-2", -80, 128], ["leaf-heart-2", -52, 100]] },
        ],
    };
    const SPREAD = 14;   // độ xoè tối đa (độ)
    const RADIUS = 280;  // bán kính cảm nhận chuột (px)

    const root = document.documentElement;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let layer, leaves = [], mouse = null, frame = 0;

    function build() {
        if (layer) layer.remove();
        leaves = [];
        const theme = root.dataset.theme;
        if (!LAYOUTS[theme]) return;
        layer = document.createElement("div");
        layer.id = "decor";
        layer.setAttribute("aria-hidden", "true");
        LAYOUTS[theme].forEach((cluster, ci) => {
            const mid = cluster.leaves.reduce((s, l) => s + l[1], 0) / cluster.leaves.length;
            cluster.leaves.forEach(([name, angle, h]) => {
                const [nw, nh] = LEAF[name];
                const el = document.createElement("div");
                el.className = "leaf";
                el.innerHTML = `<img src="${BASE}${name}.webp" alt="" draggable="false" />`;
                layer.appendChild(el);
                leaves.push({ el, cluster, ci, angle, h, w: (h * nw) / nh, side: Math.sign(angle - mid) || 1, cur: 0 });
            });
        });
        document.body.appendChild(layer);
        place();
    }

    function place() {
        const mobile = window.innerWidth < 768;
        leaves.forEach((l) => {
            const t = document.querySelector(l.cluster.target);
            const r = t && t.getBoundingClientRect();
            const hidden = !r || !r.width || (l.cluster.wide && window.innerWidth < 1280);
            l.el.style.display = hidden ? "none" : "";
            if (hidden) return;
            const k = mobile ? 0.5 : window.innerWidth < 1280 ? 0.8 : 1; // lá nhỏ lại trên màn hình hẹp để không che chữ
            const h = l.h * k, w = l.w * k;
            l.bx = r.left + l.cluster.at[0] * r.width + l.cluster.off[0];
            l.by = r.top + l.cluster.at[1] * r.height + l.cluster.off[1];
            const rad = (l.angle * Math.PI) / 180;
            l.cx = l.bx + Math.sin(rad) * h * 0.5; // tâm lá, dùng để đo khoảng cách tới chuột
            l.cy = l.by - Math.cos(rad) * h * 0.5;
            Object.assign(l.el.style, { width: w + "px", height: h + "px", left: l.bx - w / 2 + "px", top: l.by - h + "px" });
            apply(l);
        });
    }

    function apply(l) { l.el.style.transform = `rotate(${l.angle + l.cur}deg)`; }

    function onMove() {
        frame = 0;
        leaves.forEach((l) => {
            if (l.el.style.display === "none") return;
            const d = mouse ? Math.hypot(mouse.x - l.cx, mouse.y - l.cy) : Infinity;
            const p = Math.max(0, 1 - d / RADIUS);
            const next = Math.round(p * p * SPREAD * l.side * 10) / 10; // xoè ra hai phía của chùm
            if (next !== l.cur) { l.cur = next; apply(l); }
        });
    }

    if (!reduced) {
        window.addEventListener("mousemove", (e) => { mouse = { x: e.clientX, y: e.clientY }; if (!frame) frame = requestAnimationFrame(onMove); }, { passive: true });
        document.addEventListener("mouseleave", () => { mouse = null; onMove(); });
    }
    let resizeTimer;
    window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(place, 120); });

    // ---------- Bộ chọn bản (chỉ khi đang xem thử: có ?theme trên URL hoặc đã từng chọn) ----------
    function setTheme(t) {
        if (t) root.dataset.theme = t; else delete root.dataset.theme;
        try { localStorage.setItem("designTheme", t || "0"); } catch (e) {}
        document.querySelectorAll("#design-switcher button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.t === (t || ""))));
        build();
        window.dispatchEvent(new Event("resize")); // cột tài trợ tính lại số thẻ vừa khung
    }
    function switcher() {
        let reviewing = new URLSearchParams(location.search).has("theme");
        try { reviewing = reviewing || localStorage.getItem("designTheme") !== null; } catch (e) {}
        if (!reviewing) return;
        const bar = document.createElement("div");
        bar.id = "design-switcher";
        bar.innerHTML = `<span>Bản thiết kế</span>` + [["", "Gốc"], ["a", "A"], ["b", "B"], ["c", "C"]]
            .map(([t, label]) => `<button type="button" data-t="${t}" aria-pressed="${(root.dataset.theme || "") === t}">${label}</button>`).join("");
        bar.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setTheme(b.dataset.t); });
        document.body.appendChild(bar);
    }

    window.addEventListener("load", () => { switcher(); build(); setTimeout(place, 300); });
})();
