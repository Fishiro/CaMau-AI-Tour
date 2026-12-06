/* Tàu lá cọ trang trí quanh khung chat; rê chuột lại gần thì tán lá xoè nhẹ ra.
   Kèm bộ chọn bản A/B/C khi đang xem thử. Chỉ chạy khi <html> có data-theme khớp một bố cục bên dưới. */
(function () {
    // Ảnh lá cọ vuông, cuống ở góc dưới-trái (3,7% ; 99,8%), tàu lá hướng chéo lên-phải ~40°.
    // Có 2 cỡ WebP: hiển thị nhỏ dùng bản 520px cho nhẹ.
    const PALM = { small: "resource/decor/palm-leaf-520.webp", large: "resource/decor/palm-leaf-900.webp", ox: 0.037, oy: 0.998, dir: 40 };
    // Chùm lá: neo theo khung phần tử (at = tỉ lệ x,y; off = lệch px; minW = chỉ hiện từ độ rộng màn hình này,
    // chùm phía trên ẩn trên điện thoại để không che dải tài trợ và các nút);
    // lá = [góc hướng tàu lá (0 = lên, dương = theo chiều kim đồng hồ), cỡ ảnh px]; góc âm thì dùng bản lật gương
    const LAYOUTS = {
        // A · Bảng gỗ: góc trên-phải vươn lên thanh trên cùng (tránh các nút), mép trái dưới rủ xuống
        a: [
            { target: ".chat-panel", at: [0.84, 0], off: [0, 16], minW: 768, leaves: [[-12, 190], [16, 205]] },
            { target: ".chat-panel", at: [0, 0.97], off: [-4, 0], leaves: [[-150, 190], [-176, 165]] },
        ],
        // B · Kính rừng: quạt 3 tàu lá rủ xuống ở góc dưới-trái khung kính, một tàu nhỏ ở góc trên-phải
        b: [
            { target: ".chat-panel", at: [0, 0.97], off: [-4, 0], leaves: [[-124, 170], [-148, 190], [-172, 160]] },
            { target: ".chat-panel", at: [0.9, 0], off: [0, 16], minW: 768, leaves: [[16, 185]] },
        ],
        // C · Sàn gỗ: hai chùm đối xứng gần hai góc trên, vươn lên thanh gỗ như khung cửa
        c: [
            { target: ".chat-panel", at: [0.16, 0], off: [0, 16], minW: 1280, leaves: [[-14, 200], [-46, 175]] },
            { target: ".chat-panel", at: [0.84, 0], off: [0, 16], minW: 768, leaves: [[14, 200], [46, 175]] },
        ],
    };
    const SPREAD = 10;   // độ xoè tối đa (độ)
    const RADIUS = 300;  // bán kính cảm nhận chuột (px)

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
        LAYOUTS[theme].forEach((cluster) => {
            const mid = cluster.leaves.reduce((s, l) => s + l[0], 0) / cluster.leaves.length;
            cluster.leaves.forEach(([angle, size]) => {
                const flip = angle < 0; // tàu lá hướng sang trái: lật gương ảnh
                const el = document.createElement("div");
                el.className = "leaf";
                el.style.transformOrigin = `${(flip ? 1 - PALM.ox : PALM.ox) * 100}% ${PALM.oy * 100}%`;
                el.innerHTML = `<img src="${size > 320 ? PALM.large : PALM.small}" alt="" draggable="false" />`;
                layer.appendChild(el);
                leaves.push({ el, cluster, angle, size, flip, side: Math.sign(angle - mid) || (flip ? -1 : 1), cur: 0 });
            });
        });
        document.body.appendChild(layer);
        place();
    }

    function place() {
        const vw = window.innerWidth;
        const k = vw < 768 ? 0.5 : vw < 1280 ? 0.8 : 1; // lá nhỏ lại trên màn hình hẹp để không che chữ
        leaves.forEach((l) => {
            const t = document.querySelector(l.cluster.target);
            const r = t && t.getBoundingClientRect();
            const hidden = !r || !r.width || vw < (l.cluster.minW || 0);
            l.el.style.display = hidden ? "none" : "";
            if (hidden) return;
            const s = l.size * k;
            const ox = l.flip ? 1 - PALM.ox : PALM.ox;
            const bx = r.left + l.cluster.at[0] * r.width + l.cluster.off[0];
            const by = r.top + l.cluster.at[1] * r.height + l.cluster.off[1];
            const rad = (l.angle * Math.PI) / 180;
            l.cx = bx + Math.sin(rad) * s * 0.6; // giữa tàu lá, dùng để đo khoảng cách tới chuột
            l.cy = by - Math.cos(rad) * s * 0.6;
            Object.assign(l.el.style, { width: s + "px", height: s + "px", left: bx - ox * s + "px", top: by - PALM.oy * s + "px" });
            apply(l);
        });
    }

    // Ảnh gốc đã nghiêng 40°: xoay thêm (góc mong muốn - 40°); bản lật gương nghiêng -40°
    function apply(l) {
        const rot = l.angle + l.cur - (l.flip ? -PALM.dir : PALM.dir);
        l.el.style.transform = `rotate(${rot}deg)${l.flip ? " scaleX(-1)" : ""}`;
    }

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

    // ---------- Bộ chọn bản A/B/C (xem thử) ----------
    function setTheme(t) {
        root.dataset.theme = t;
        try { localStorage.setItem("designTheme", t); } catch (e) {}
        document.querySelectorAll("#design-switcher button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.t === t)));
        build();
        window.dispatchEvent(new Event("resize")); // cột tài trợ tính lại số thẻ vừa khung
    }
    function switcher() {
        const bar = document.createElement("div");
        bar.id = "design-switcher";
        bar.innerHTML = `<span>Bản thiết kế</span>` + ["a", "b", "c"]
            .map((t) => `<button type="button" data-t="${t}" aria-pressed="${root.dataset.theme === t}">${t.toUpperCase()}</button>`).join("");
        bar.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setTheme(b.dataset.t); });
        document.body.appendChild(bar);
    }

    window.addEventListener("load", () => { switcher(); build(); setTimeout(place, 300); });
})();
