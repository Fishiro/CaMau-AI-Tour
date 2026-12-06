/* Cành tràm trang trí quanh khung chat; rê chuột lại gần thì tán lá xoè nhẹ ra.
   Kèm bộ chọn bản A/B/C khi đang xem thử. Chỉ chạy khi <html> có data-theme khớp một bố cục bên dưới. */
(function () {
    // 2 biến thể cành tràm (WebP nền trong, đã khử viền màu): cuống ở mép trái, cành vươn sang phải.
    // ar = cao/rộng, (ox, oy) = vị trí cuống theo tỉ lệ ảnh, dir = hướng cành gốc (0 = lên, theo chiều kim đồng hồ).
    // Mỗi biến thể có bản 560px (hiển thị nhỏ) và 960px.
    const BRANCH = {
        t1: { src: "resource/decor/canh-la-tram-1", ar: 447 / 960, ox: 0.004, oy: 0.752, dir: 84 },
        t2: { src: "resource/decor/canh-la-tram-2", ar: 521 / 960, ox: 0.004, oy: 0.856, dir: 74 },
    };
    // Chùm cành: neo theo khung phần tử (at = tỉ lệ x,y; off = lệch px; minW = chỉ hiện từ độ rộng màn hình này,
    // chùm phía trên ẩn trên điện thoại để không che dải tài trợ và các nút);
    // cành = [biến thể, hướng cành (0 = lên, dương = theo chiều kim đồng hồ), rộng px]; hướng âm thì dùng bản lật gương
    const LAYOUTS = {
        // A · Bảng gỗ: cành gác dọc mép trên khung từ góc phải, cành vươn ra khoảng trống bên trái phía dưới
        a: [
            { target: ".chat-panel", at: [1, 0], off: [12, -6], minW: 768, leaves: [["t1", -78, 300], ["t2", -108, 230]] },
            { target: ".chat-panel", at: [0, 0.96], off: [4, 0], leaves: [["t2", -104, 260], ["t1", -134, 210]] },
        ],
        // B · Kính rừng: quạt cành vươn ra khoảng trống bên trái phía dưới, một cành gác mép trên bên phải
        b: [
            { target: ".chat-panel", at: [0, 0.96], off: [4, 0], leaves: [["t1", -96, 250], ["t2", -124, 280], ["t1", -150, 210]] },
            { target: ".chat-panel", at: [1, 0], off: [12, -6], minW: 768, leaves: [["t2", -82, 280]] },
        ],
        // C · Sàn gỗ: hai cành đối xứng gác lên mép trên khung (cành trái lùi vào để không chạm tên trên thanh trên cùng)
        c: [
            { target: ".chat-panel", at: [0.12, 0], off: [0, -6], minW: 1280, leaves: [["t1", 78, 270], ["t2", 106, 210]] },
            { target: ".chat-panel", at: [1, 0], off: [12, -6], minW: 768, leaves: [["t1", -78, 290], ["t2", -106, 220]] },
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
            const mid = cluster.leaves.reduce((s, l) => s + l[1], 0) / cluster.leaves.length;
            cluster.leaves.forEach(([variant, angle, width]) => {
                const b = BRANCH[variant];
                const flip = angle < 0; // cành hướng sang trái: lật gương ảnh
                const el = document.createElement("div");
                el.className = "leaf";
                // Lật gương quanh chính điểm cuống (scaleX(-1)) thì cành quay sang trái, cuống vẫn đứng yên
                el.style.transformOrigin = `${b.ox * 100}% ${b.oy * 100}%`;
                el.innerHTML = `<img src="${b.src}-${width > 340 ? 960 : 560}.webp" alt="" draggable="false" />`;
                layer.appendChild(el);
                leaves.push({ el, cluster, b, angle, width, flip, side: Math.sign(angle - mid) || (flip ? -1 : 1), cur: 0 });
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
            const w = l.width * k, h = w * l.b.ar;
            const bx = r.left + l.cluster.at[0] * r.width + l.cluster.off[0];
            const by = r.top + l.cluster.at[1] * r.height + l.cluster.off[1];
            const rad = (l.angle * Math.PI) / 180;
            l.cx = bx + Math.sin(rad) * w * 0.5; // giữa cành, dùng để đo khoảng cách tới chuột
            l.cy = by - Math.cos(rad) * w * 0.5;
            Object.assign(l.el.style, { width: w + "px", height: h + "px", left: bx - l.b.ox * w + "px", top: by - l.b.oy * h + "px" });
            apply(l);
        });
    }

    // Ảnh gốc đã có hướng dir: xoay thêm (hướng mong muốn - dir); bản lật gương có hướng -dir
    function apply(l) {
        const rot = l.angle + l.cur - (l.flip ? -l.b.dir : l.b.dir);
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
