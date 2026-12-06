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
    // Chùm cành: cuống luôn giấu dưới một thanh (thanh trên cùng hoặc footer, nằm trên lớp lá), chỉ lộ phần lá.
    // x = [phần tử, tỉ lệ ngang, lệch px] (canh theo khung chat); y = [phần tử, tỉ lệ dọc, lệch px] (điểm nằm trong thanh che cuống);
    // minW = chỉ hiện từ độ rộng màn hình này (footer ẩn trên điện thoại nên chùm dưới cũng ẩn);
    // cành = [biến thể, hướng cành (0 = lên, dương = theo chiều kim đồng hồ), rộng px]; hướng âm thì dùng bản lật gương
    const TOP = [".app-header", 1, -16], BOTTOM = [".app-footer", 0, 16];
    const LAYOUTS = {
        // A · Bảng gỗ: cành rủ từ dưới thanh trên cùng xuống góc phải khung, cành vươn từ dưới footer lên khoảng trống bên trái
        a: [
            { x: [".chat-panel", 0.94, 0], y: TOP, minW: 768, leaves: [["t1", -158, 280], ["t2", -132, 230]] },
            { x: [".chat-panel", 0, -10], y: BOTTOM, minW: 768, leaves: [["t2", -22, 260], ["t1", -52, 210]] },
        ],
        // B · Kính rừng: cành rủ xuống phần ảnh bên phải thẻ chào (không che chữ), quạt cành vươn từ footer lên khoảng trống bên trái
        b: [
            { x: [".chat-panel", 0.97, 0], y: TOP, minW: 768, leaves: [["t2", -150, 270], ["t1", -122, 215]] },
            { x: [".chat-panel", 0, -10], y: BOTTOM, minW: 768, leaves: [["t1", -14, 240], ["t2", -40, 270], ["t1", -66, 200]] },
        ],
        // C · Sàn gỗ: hai cành rủ xuống từ dưới thanh gỗ: bên trái rủ ra ngoài mép khung, bên phải rủ xuống phần ảnh thẻ chào
        c: [
            { x: [".chat-panel", 0, -8], y: TOP, minW: 1280, leaves: [["t1", -160, 260], ["t2", -136, 210]] },
            { x: [".chat-panel", 0.9, 0], y: TOP, minW: 768, leaves: [["t1", -160, 270], ["t2", -134, 215]] },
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
        // Gắn vào cùng khung với thanh trên cùng/footer (khung này có ngữ cảnh xếp lớp riêng) để hai thanh che được cuống cành
        (document.querySelector(".app-header")?.parentElement || document.body).appendChild(layer);
        place();
    }

    function anchor([sel, frac, off], horizontal) {
        const el = document.querySelector(sel);
        const r = el && el.getBoundingClientRect();
        if (!r || !r.width || !r.height) return null; // phần tử đang ẩn ở cỡ màn hình này
        return horizontal ? r.left + frac * r.width + off : r.top + frac * r.height + off;
    }

    function place() {
        const vw = window.innerWidth;
        const k = vw < 1280 ? 0.8 : 1; // cành nhỏ lại trên màn hình hẹp để không che chữ
        leaves.forEach((l) => {
            const bx = anchor(l.cluster.x, true), by = anchor(l.cluster.y, false);
            const hidden = bx === null || by === null || vw < (l.cluster.minW || 0);
            l.el.style.display = hidden ? "none" : "";
            if (hidden) return;
            const w = l.width * k, h = w * l.b.ar;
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
