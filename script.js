// 外部配信の GSAP / ScrollTrigger / Lenis が読めなくても、本文とメニューは使えるようにする
const hasGsap = typeof gsap !== 'undefined';
const hasScrollTrigger = hasGsap && typeof ScrollTrigger !== 'undefined';

// Use native scrolling and static decorative backgrounds on touch devices.
const lightweightMotion = !hasGsap || window.matchMedia('(max-width: 900px), (pointer: coarse), (prefers-reduced-motion: reduce)').matches;

if (lightweightMotion) {
    document.querySelector('.loader')?.remove();
    document.body.classList.add('loaded', 'lightweight-mode');
}

// Initialize Lenis for smooth scrolling
const lenis = (lightweightMotion || typeof Lenis === 'undefined') ? null : new Lenis({
    duration: 1.2,
    easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
    direction: 'vertical',
    gestureDirection: 'vertical',
    smooth: true,
    mouseMultiplier: 1,
    smoothTouch: false,
    touchMultiplier: 2,
});

function raf(time) {
    lenis.raf(time);
    requestAnimationFrame(raf);
}

if (lenis) requestAnimationFrame(raf);

// GSAP Setup
if (hasScrollTrigger) gsap.registerPlugin(ScrollTrigger);

// Custom Cursor
const cursorDot = document.querySelector('.cursor-dot');
const cursorOutline = document.querySelector('.cursor-outline');

window.addEventListener('mousemove', (e) => {
    const posX = e.clientX;
    const posY = e.clientY;

    // Dot follows instantly
    cursorDot.style.left = `${posX}px`;
    cursorDot.style.top = `${posY}px`;

    // Outline follows with delay
    cursorOutline.animate({
        left: `${posX}px`,
        top: `${posY}px`
    }, { duration: 500, fill: "forwards" });
});

// Add hover effect to interactive elements
const interactiveElements = document.querySelectorAll('a, button, .service-card, .work-card, .blog-card, .str-card');
interactiveElements.forEach(el => {
    el.addEventListener('mouseenter', () => {
        cursorOutline.classList.add('hovered');
    });
    el.addEventListener('mouseleave', () => {
        cursorOutline.classList.remove('hovered');
    });
});

// Loading Animation
window.addEventListener('load', () => {
    if (lightweightMotion) return;
    const tl = gsap.timeline();

    tl.to('.loader-bar', {
        width: '100%',
        duration: 1.5,
        ease: 'power2.inOut'
    })
        .to('.loader', {
            y: '-100%',
            duration: 1,
            ease: 'power4.inOut',
            delay: 0.2,
            onComplete: () => {
                document.body.classList.add('loaded');
            }
        })
        .to('main', {
            opacity: 1,
            duration: 0.5
        }, '-=0.5')
        .to('.hero-title .word', {
            y: 0,
            stagger: 0.1,
            duration: 1,
            ease: 'power4.out'
        }, '-=0.5')
        .to('.hero-subtitle', {
            opacity: 1,
            y: 0,
            duration: 1,
            ease: 'power2.out'
        }, '-=0.8');
});

/* ============================================================
   CanvasBg — セクション背景キャンバス 再利用クラス
   ヒーローと同じ「グラデーション煙 + ネットワーク粒々」を
   任意のセクションに1行で適用できる

   Usage:
     new CanvasBg('.strengths')
     new CanvasBg('.strengths', { orbCount: 6, orbBlur: 60 })

   Options:
     colors          — オーブの色配列
     orbCount        — オーブ数 (default: 8)
     bgColor         — キャンバス背景色 (default: '#ffffff')
     orbBlur         — CSS blur量px (default: 80)
     orbOpacity      — オーブcanvas opacity (default: 0.8)
     netOpacity      — ネットcanvas opacity (default: 0.7)
     netParticleCount— パーティクル数 (default: 60)
     netConnectionDist— 接続距離px (default: 130)
   ============================================================ */
class CanvasBg {
    constructor(target, opts = {}) {
        this.el = typeof target === 'string'
            ? document.querySelector(target) : target;
        if (!this.el) return;

        this.opts = Object.assign({
            colors: [
                'rgba(16, 185, 129, 0.4)',
                'rgba(5, 150, 105, 0.35)',
                'rgba(245, 158, 11, 0.35)',
                'rgba(251, 191, 36, 0.4)',
                'rgba(59, 130, 246, 0.2)',
            ],
            orbCount: 8,
            bgColor: '#ffffff',
            orbBlur: 80,
            orbOpacity: 0.8,
            netOpacity: 0.7,
            netParticleCount: 60,
            netConnectionDist: 130,
        }, opts);

        if (getComputedStyle(this.el).position === 'static') {
            this.el.style.position = 'relative';
        }

        this._orbCanvas = this._makeCanvas('cbg-orbs', this.opts.orbBlur, this.opts.orbOpacity, 0);
        this._orbCtx    = this._orbCanvas.getContext('2d');
        this._netCanvas = this._makeCanvas('cbg-net', 0, this.opts.netOpacity, 1);
        this._netCtx    = this._netCanvas.getContext('2d');

        this._resize();
        this._initOrbs();
        this._initNet();
        this._animOrbs();
        this._animNet();

        this._ro = new ResizeObserver(() => {
            this._resize();
            this._initOrbs();
            this._initNet();
        });
        this._ro.observe(this.el);
    }

    _makeCanvas(cls, blur, opacity, zIdx) {
        const c = document.createElement('canvas');
        c.className = cls;
        c.style.cssText = [
            'position:absolute', 'top:0', 'left:0',
            'width:100%', 'height:100%',
            blur ? `filter:blur(${blur}px)` : '',
            `opacity:${opacity}`,
            'pointer-events:none',
            `z-index:${zIdx}`,
        ].join(';');
        this.el.insertBefore(c, this.el.firstChild);
        return c;
    }

    _resize() {
        this.w = this.el.offsetWidth;
        this.h = this.el.offsetHeight;
        this._orbCanvas.width  = this.w;
        this._orbCanvas.height = this.h;
        this._netCanvas.width  = this.w;
        this._netCanvas.height = this.h;
    }

    _initOrbs() {
        const { w, h, opts } = this;
        this._orbs = Array.from({ length: opts.orbCount }, () => {
            const base = Math.min(w, h) * (0.4 + Math.random() * 0.3);
            return {
                x: Math.random() * w, y: Math.random() * h,
                _base: base, radius: base,
                color: opts.colors[Math.floor(Math.random() * opts.colors.length)],
                angle: Math.random() * Math.PI * 2,
                velocity: Math.random() * 0.3 + 0.1,
                angleSpeed: (Math.random() - 0.5) * 0.005,
                pulseAngle: Math.random() * Math.PI * 2,
                pulseSpeed: 0.01 + Math.random() * 0.01,
            };
        });
    }

    _initNet() {
        const { w, h, opts } = this;
        const count = w < 768
            ? Math.floor(opts.netParticleCount * 0.45)
            : opts.netParticleCount;
        this._netPs = Array.from({ length: count }, () => ({
            x: Math.random() * w, y: Math.random() * h,
            vx: (Math.random() - 0.5) * 0.5,
            vy: (Math.random() - 0.5) * 0.5,
            size: Math.random() * 1.5 + 0.5,
        }));
    }

    _animOrbs() {
        const ctx = this._orbCtx;
        ctx.fillStyle = this.opts.bgColor;
        ctx.fillRect(0, 0, this.w, this.h);

        this._orbs.forEach(o => {
            o.x += Math.cos(o.angle) * o.velocity;
            o.y += Math.sin(o.angle) * o.velocity;
            o.angle += o.angleSpeed;
            o.pulseAngle += o.pulseSpeed;
            o.radius = o._base + Math.sin(o.pulseAngle) * (o._base * 0.15);
            const buf = o.radius;
            if (o.x < -buf) o.x = this.w + buf;
            if (o.x > this.w + buf) o.x = -buf;
            if (o.y < -buf) o.y = this.h + buf;
            if (o.y > this.h + buf) o.y = -buf;

            const g = ctx.createRadialGradient(o.x, o.y, 0, o.x, o.y, o.radius);
            g.addColorStop(0, o.color);
            g.addColorStop(1, 'rgba(255,255,255,0)');
            ctx.fillStyle = g;
            ctx.beginPath();
            ctx.arc(o.x, o.y, o.radius, 0, Math.PI * 2);
            ctx.fill();
        });

        this._rafOrbs = requestAnimationFrame(() => this._animOrbs());
    }

    _animNet() {
        const ctx = this._netCtx;
        const ps  = this._netPs;
        const dist = this.opts.netConnectionDist;
        ctx.clearRect(0, 0, this.w, this.h);

        ps.forEach(p => {
            p.x += p.vx; p.y += p.vy;
            if (p.x < 0 || p.x > this.w) p.vx *= -1;
            if (p.y < 0 || p.y > this.h) p.vy *= -1;
            ctx.beginPath();
            ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
            ctx.fillStyle = 'rgba(16,185,129,0.6)';
            ctx.fill();
        });

        for (let i = 0; i < ps.length; i++) {
            for (let j = i + 1; j < ps.length; j++) {
                const dx = ps[i].x - ps[j].x;
                const dy = ps[i].y - ps[j].y;
                const d  = Math.sqrt(dx * dx + dy * dy);
                if (d < dist) {
                    ctx.beginPath();
                    ctx.strokeStyle = `rgba(16,185,129,${(1 - d / dist) * 0.2})`;
                    ctx.lineWidth = 0.5;
                    ctx.moveTo(ps[i].x, ps[i].y);
                    ctx.lineTo(ps[j].x, ps[j].y);
                    ctx.stroke();
                }
            }
        }

        this._rafNet = requestAnimationFrame(() => this._animNet());
    }

    destroy() {
        cancelAnimationFrame(this._rafOrbs);
        cancelAnimationFrame(this._rafNet);
        this._ro.disconnect();
        this._orbCanvas.remove();
        this._netCanvas.remove();
    }
}

// ---- Strengths セクションに適用 ----
const compactBackground = window.matchMedia('(max-width: 900px), (pointer: coarse)');
const reducedBackgroundMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

// Hero Canvas Animation (Organic Gradient Smoke)
// hero-canvas が無いページ(about/contact/service-ai等)でも script.js 全体が
// 停止しないようnullガードする(以降のmagnetic button/scroll reveal等を守るため)
const canvas = document.getElementById('hero-canvas');
const ctx = canvas ? canvas.getContext('2d') : null;

let width, height;
let orbs = [];

function resize() {
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    const scale = compactBackground.matches ? 0.4 : 1;
    canvas.width = Math.max(1, Math.round(width * scale));
    canvas.height = Math.max(1, Math.round(height * scale));
    ctx.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
}

class Orb {
    constructor() {
        this.init();
    }

    init() {
        this.x = Math.random() * width;
        this.y = Math.random() * height;

        // Much larger radius for diffuse, cloud-like effect
        const baseSize = Math.min(width, height);
        this.radius = baseSize * (0.4 + Math.random() * 0.3);
        this.baseRadius = this.radius;

        // More vibrant, stylish colors with higher opacity for impact
        const colors = [
            'rgba(16, 185, 129, 0.4)',  // Vibrant Emerald
            'rgba(5, 150, 105, 0.35)',  // Deep Green
            'rgba(245, 158, 11, 0.35)', // Rich Amber
            'rgba(251, 191, 36, 0.4)',  // Bright Yellow
            'rgba(59, 130, 246, 0.2)'   // Subtle Blue accent for depth
        ];
        this.color = colors[Math.floor(Math.random() * colors.length)];

        // Organic movement parameters
        this.angle = Math.random() * Math.PI * 2;
        this.velocity = Math.random() * 0.3 + 0.1; // Slightly faster for more life
        this.angleSpeed = (Math.random() - 0.5) * 0.005;

        // Breathing/Fluctuation parameters
        this.pulseAngle = Math.random() * Math.PI * 2;
        this.pulseSpeed = 0.01 + Math.random() * 0.01;
    }

    update(step) {
        // Slow drift
        this.x += Math.cos(this.angle) * this.velocity * step;
        this.y += Math.sin(this.angle) * this.velocity * step;
        this.angle += this.angleSpeed * step;

        // Repel from center (Text area protection)
        const centerX = width / 2;
        const centerY = height / 2;
        // Define a safe zone radius based on screen size (roughly covering the text area)
        const safeRadius = Math.min(width, height) * 0.35;

        const dx = this.x - centerX;
        const dy = this.y - centerY;
        const distance = Math.sqrt(dx * dx + dy * dy);

        // If orb is within the safe zone, push it away gently
        if (distance < safeRadius) {
            const angleToOrb = Math.atan2(dy, dx);
            // The closer to center, the stronger the push
            const pushForce = (safeRadius - distance) * 0.02;

            this.x += Math.cos(angleToOrb) * pushForce * step;
            this.y += Math.sin(angleToOrb) * pushForce * step;
        }

        // Pulse/Breathe (Fluctuate size)
        this.pulseAngle += this.pulseSpeed * step;
        this.radius = this.baseRadius + Math.sin(this.pulseAngle) * (this.baseRadius * 0.15);

        // Wrap around screen smoothly but respect the center repulsion
        // We only wrap if they go too far off screen, to keep them in the "surrounding" area
        const buffer = this.radius;
        if (this.x < -buffer) this.x = width + buffer;
        if (this.x > width + buffer) this.x = -buffer;
        if (this.y < -buffer) this.y = height + buffer;
        if (this.y > height + buffer) this.y = -buffer;
    }

    draw() {
        // Create gradient from center
        const gradient = ctx.createRadialGradient(this.x, this.y, 0, this.x, this.y, this.radius);
        gradient.addColorStop(0, this.color);
        gradient.addColorStop(1, 'rgba(255, 255, 255, 0)');

        ctx.fillStyle = gradient;
        ctx.beginPath();
        ctx.arc(this.x, this.y, this.radius, 0, Math.PI * 2);
        ctx.fill();
    }
}

function initOrbs() {
    orbs = [];
    // Fewer orbs but larger to prevent muddying
    const orbCount = compactBackground.matches ? 5 : 8;
    for (let i = 0; i < orbCount; i++) {
        orbs.push(new Orb());
    }
}

function animateCanvas(step) {
    // Clear with white
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, width, height);

    // Soft blending
    ctx.globalCompositeOperation = 'source-over';

    orbs.forEach(orb => {
        orb.update(step);
        orb.draw();
    });

}

// Scroll Animations
const splitTypes = hasScrollTrigger ? document.querySelectorAll('.split-text') : [];

splitTypes.forEach((char, i) => {
    // Simple fade up for text blocks
    gsap.from(char, {
        scrollTrigger: {
            trigger: char,
            start: 'top 80%',
            end: 'top 20%',
            scrub: false,
        },
        y: 50,
        opacity: 0,
        duration: 1,
        ease: 'power3.out'
    });
});

// Section Titles & Headers Animation
const sectionHeaders = hasScrollTrigger ? document.querySelectorAll('.section-header') : [];
sectionHeaders.forEach(header => {
    gsap.from(header.children, {
        scrollTrigger: {
            trigger: header,
            start: 'top 80%',
        },
        y: 50,
        opacity: 0,
        duration: 1,
        stagger: 0.2,
        ease: 'power3.out'
    });
});

// Service Cards Animation
(hasScrollTrigger ? gsap.utils.toArray('.service-card') : []).forEach((card, i) => {
    gsap.from(card, {
        scrollTrigger: {
            trigger: card,
            start: 'top 85%',
        },
        y: 50,
        opacity: 0,
        duration: 0.8,
        delay: i % 3 * 0.1, // Stagger effect based on column
        ease: 'power3.out'
    });
});

// Work Cards Animation
(hasScrollTrigger ? gsap.utils.toArray('.work-card') : []).forEach((card, i) => {
    gsap.from(card, {
        scrollTrigger: {
            trigger: card,
            start: 'top 85%',
        },
        y: 50,
        opacity: 0,
        duration: 0.8,
        ease: 'power3.out'
    });
});

// Blog Infinite Auto-Scroll
// .blog-track が無いページ(Media一覧以外の全ページ)では何もしない
const blogTrack = document.querySelector('.blog-track');
const blogCards = document.querySelectorAll('.blog-card');

if (blogTrack && !lightweightMotion) {
    // Clone cards for seamless loop
    blogCards.forEach(card => {
        const clone = card.cloneNode(true);
        blogTrack.appendChild(clone);
    });

    // Auto-scroll animation (Flowing to the right: -50% -> 0%)
    // If you want it to flow left, change to: 0% -> -50%
    gsap.fromTo(blogTrack, {
        xPercent: -50
    }, {
        xPercent: 0,
        duration: 20, // Adjust speed here
        ease: "none",
        repeat: -1
    });

    // Pause on hover
    blogTrack.addEventListener('mouseenter', () => {
        gsap.to(blogTrack, { timeScale: 0, duration: 0.5 });
    });
    blogTrack.addEventListener('mouseleave', () => {
        gsap.to(blogTrack, { timeScale: 1, duration: 0.5 });
    });
}

// About Content Animation
if (hasScrollTrigger) gsap.from('.about-content > *', {
    scrollTrigger: {
        trigger: '.about-content',
        start: 'top 80%',
    },
    y: 30,
    opacity: 0,
    duration: 1,
    stagger: 0.1,
    ease: 'power3.out'
});

// Service Cards Hover Effect (Mouse tracking gradient)
const cards = document.querySelectorAll('.service-card');
cards.forEach(card => {
    card.addEventListener('mousemove', (e) => {
        const rect = card.getBoundingClientRect();
        const x = e.clientX - rect.left;
        const y = e.clientY - rect.top;

        card.style.setProperty('--mouse-x', `${x}px`);
        card.style.setProperty('--mouse-y', `${y}px`);
    });
});

// Magnetic Buttons
const magneticBtns = hasGsap ? document.querySelectorAll('.magnetic') : [];
magneticBtns.forEach(btn => {
    btn.addEventListener('mousemove', (e) => {
        const rect = btn.getBoundingClientRect();
        const x = e.clientX - rect.left - rect.width / 2;
        const y = e.clientY - rect.top - rect.height / 2;

        gsap.to(btn, {
            x: x * 0.3,
            y: y * 0.3,
            duration: 0.3,
            ease: 'power2.out'
        });
    });

    btn.addEventListener('mouseleave', () => {
        gsap.to(btn, {
            x: 0,
            y: 0,
            duration: 0.5,
            ease: 'elastic.out(1, 0.3)'
        });
    });
});

// Parallax for About Image
if (hasScrollTrigger) gsap.to('.visual-box', {
    scrollTrigger: {
        trigger: '.about',
        start: 'top bottom',
        end: 'bottom top',
        scrub: 1
    },
    y: -50,
    rotation: 5
});

// Network Animation (Digital Constellation)
const netCanvas = document.getElementById('network-canvas');
const netCtx = netCanvas ? netCanvas.getContext('2d') : null;

let netWidth, netHeight;
let netParticles = [];
let netParticleCount = 80; // Default
let netConnectionDist = 150; // Default

function initNetwork() {
    netWidth = netCanvas.width = netCanvas.clientWidth;
    netHeight = netCanvas.height = netCanvas.clientHeight;
    netParticles = [];

    // Adjust for mobile
    if (compactBackground.matches) {
        netParticleCount = 24; // Fewer particles on mobile
        netConnectionDist = 100; // Shorter connection distance
    } else {
        netParticleCount = 80;
        netConnectionDist = 150;
    }

    for (let i = 0; i < netParticleCount; i++) {
        netParticles.push(new NetParticle());
    }
}

class NetParticle {
    constructor() {
        this.x = Math.random() * netWidth;
        this.y = Math.random() * netHeight;
        this.vx = (Math.random() - 0.5) * 0.5; // Very slow movement
        this.vy = (Math.random() - 0.5) * 0.5;
        this.size = Math.random() * 1.5 + 0.5; // Small dots
    }

    update(step) {
        this.x += this.vx * step;
        this.y += this.vy * step;

        // Bounce off edges
        if (this.x < 0 || this.x > netWidth) this.vx *= -1;
        if (this.y < 0 || this.y > netHeight) this.vy *= -1;
    }

    draw() {
        netCtx.beginPath();
        netCtx.arc(this.x, this.y, this.size, 0, Math.PI * 2);
        netCtx.fillStyle = 'rgba(16, 185, 129, 0.6)'; // Emerald Green
        netCtx.fill();
    }
}

function animateNetwork(step) {
    netCtx.clearRect(0, 0, netWidth, netHeight);

    for (let i = 0; i < netParticles.length; i++) {
        netParticles[i].update(step);
        netParticles[i].draw();

        // Connect particles
        for (let j = i + 1; j < netParticles.length; j++) {
            let dx = netParticles[i].x - netParticles[j].x;
            let dy = netParticles[i].y - netParticles[j].y;
            let distance = Math.sqrt(dx * dx + dy * dy);

            if (distance < netConnectionDist) {
                netCtx.beginPath();
                // Fade out line as distance increases
                let opacity = 1 - (distance / netConnectionDist);
                // Very subtle line (max opacity 0.2)
                netCtx.strokeStyle = `rgba(16, 185, 129, ${opacity * 0.2})`;
                netCtx.lineWidth = 0.5;
                netCtx.moveTo(netParticles[i].x, netParticles[i].y);
                netCtx.lineTo(netParticles[j].x, netParticles[j].y);
                netCtx.stroke();
            }
        }
    }

}

// Both fixed backgrounds share a frame clock. Movement uses elapsed time in
// 60 Hz steps so limiting mobile paint frequency keeps the same drift speed.
if (ctx || netCtx) {
    const strengths = document.querySelector('.strengths');
    let strengthsBackground = null;
    let frame = 0;
    let lastSmoke = null;
    let lastNetwork = null;

    function draw(time) {
        const compact = compactBackground.matches;
        const smokeElapsed = lastSmoke === null ? 0 : time - lastSmoke;
        const netElapsed = lastNetwork === null ? 0 : time - lastNetwork;
        if (ctx && (lastSmoke === null || !compact || smokeElapsed >= 1000 / 15 - 0.1)) {
            animateCanvas(Math.min(smokeElapsed, 100) * 0.06);
            lastSmoke = time;
        }
        if (netCtx && (lastNetwork === null || !compact || netElapsed >= 1000 / 30 - 0.1)) {
            animateNetwork(Math.min(netElapsed, 100) * 0.06);
            lastNetwork = time;
        }
        frame = requestAnimationFrame(draw);
    }

    function syncBackground() {
        cancelAnimationFrame(frame);
        lastSmoke = null;
        lastNetwork = null;
        const active = !document.hidden && !reducedBackgroundMotion.matches;
        if ((!active || compactBackground.matches) && strengthsBackground) {
            strengthsBackground.destroy();
            strengthsBackground = null;
        }
        if (!active) return;
        if (ctx && (width !== window.innerWidth || height !== window.innerHeight ||
            canvas.width !== Math.round(window.innerWidth * (compactBackground.matches ? 0.4 : 1)))) {
            resize();
            initOrbs();
        }
        if (netCtx && (netWidth !== window.innerWidth || netHeight !== window.innerHeight ||
            netParticles.length !== (compactBackground.matches ? 24 : 80))) initNetwork();
        if (strengths && !compactBackground.matches && !strengthsBackground) {
            strengthsBackground = new CanvasBg(strengths);
        }
        frame = requestAnimationFrame(draw);
    }

    window.addEventListener('resize', syncBackground);
    document.addEventListener('visibilitychange', syncBackground);
    reducedBackgroundMotion.addEventListener('change', syncBackground);
    compactBackground.addEventListener('change', syncBackground);
    syncBackground();
}

// Work Tabs Logic
document.addEventListener('DOMContentLoaded', () => {
    const workTabs = document.querySelectorAll('.work-tab');
    const workCards = document.querySelectorAll('.work-card');

    if (workTabs.length > 0) {
        // Initial setup: Ensure correct visibility based on active tab (default AI)
        // HTML already has 'hidden' class on creative cards, but let's be safe

        workTabs.forEach(tab => {
            tab.addEventListener('click', () => {
                // Active tab styling
                workTabs.forEach(t => t.classList.remove('active'));
                tab.classList.add('active');

                const filter = tab.getAttribute('data-filter');

                workCards.forEach(card => {
                    const category = card.getAttribute('data-category');

                    if (filter === 'all' || category === filter) {
                        card.classList.remove('hidden');
                        // Simple fade in
                        card.style.opacity = '0';
                        card.style.transform = 'translateY(20px)';

                        // Use requestAnimationFrame for smoother transition start
                        requestAnimationFrame(() => {
                            setTimeout(() => {
                                card.style.transition = 'all 0.4s ease';
                                card.style.opacity = '1';
                                card.style.transform = 'translateY(0)';
                            }, 50);
                        });
                    } else {
                        card.classList.add('hidden');
                    }
                });

                // Refresh ScrollTrigger to recalculate positions
                if (hasScrollTrigger) {
                    setTimeout(() => ScrollTrigger.refresh(), 100);
                }
            });
        });
    }

    // ── UseCase Cards: scroll reveal ──
    const ucCards = document.querySelectorAll('.uc-card');
    if (ucCards.length) {
        const ucObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('is-visible');
                    ucObserver.unobserve(entry.target);
                }
            });
        }, { threshold: 0.12 });
        ucCards.forEach(card => ucObserver.observe(card));

        // Mouse glow follow
        ucCards.forEach(card => {
            card.addEventListener('mousemove', (e) => {
                const rect = card.getBoundingClientRect();
                const x = ((e.clientX - rect.left) / rect.width) * 100;
                const y = ((e.clientY - rect.top) / rect.height) * 100;
                card.style.setProperty('--mouse-x', `${x}%`);
                card.style.setProperty('--mouse-y', `${y}%`);
            });
        });
    }

    // ── Strengths Section: scroll reveal + digital glow ──
    const strCards = document.querySelectorAll('.str-card');
    if (strCards.length) {
        const strObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('is-visible');
                    strObserver.unobserve(entry.target);
                }
            });
        }, { threshold: 0.12 });

        strCards.forEach(card => {
            strObserver.observe(card);

            // Mouse-position radial glow (CSS custom props)
            card.addEventListener('mousemove', (e) => {
                const rect = card.getBoundingClientRect();
                const x = ((e.clientX - rect.left) / rect.width) * 100;
                const y = ((e.clientY - rect.top) / rect.height) * 100;
                card.style.setProperty('--str-mx', `${x}%`);
                card.style.setProperty('--str-my', `${y}%`);
            });
        });
    }

    // ── Contact Form: 受付（tools/contact-relay/contact.php）へ送り、成功と返った時だけ完了ページへ進む ──
    const contactForm = document.querySelector('.js-contact-form');
    if (contactForm) setupContactForm(contactForm);

    // ── Mobile Navigation Drawer (.menu-toggle 搭載ページ共通：index / case-* / media-*・Designer設計 2026-12-18) ──
    const menuToggle = document.querySelector('.menu-toggle');
    const desktopNav = document.querySelector('.desktop-nav');
    const siteHeader = document.querySelector('.header');
    if (menuToggle && desktopNav) {
        const panelId = 'mobile-nav-panel';
        const desktopMql = window.matchMedia('(min-width: 769px)');
        menuToggle.setAttribute('role', 'button');
        menuToggle.setAttribute('aria-label', 'メニューを開く');
        menuToggle.setAttribute('aria-expanded', 'false');
        menuToggle.setAttribute('aria-controls', panelId);
        const syncToggleA11y = () => {
            if (desktopMql.matches) {
                menuToggle.setAttribute('tabindex', '-1');
                menuToggle.setAttribute('aria-hidden', 'true');
            } else {
                menuToggle.setAttribute('tabindex', '0');
                menuToggle.removeAttribute('aria-hidden');
            }
        };
        syncToggleA11y();

        const jaMap = {
            'service': '事業紹介',
            'work': '制作・開発事例',
            'media': 'メディア',
            'about us': '私たちについて',
            'contact': 'お問い合わせ'
        };

        const backdrop = document.createElement('div');
        backdrop.className = 'mobile-nav-backdrop';
        backdrop.setAttribute('aria-hidden', 'true');

        const panel = document.createElement('nav');
        panel.id = panelId;
        panel.className = 'mobile-nav-panel';
        panel.setAttribute('data-mobile-menu', 'true');
        panel.setAttribute('aria-label', 'モバイルナビゲーション');
        panel.setAttribute('aria-hidden', 'true');

        const list = document.createElement('ul');
        list.className = 'mobile-nav-list';
        let contactHref = 'contact.html';
        const currentFile = (window.location.pathname.split('/').pop() || 'index.html').toLowerCase();

        desktopNav.querySelectorAll('a').forEach((origLink) => {
            const label = (origLink.textContent || '').trim();
            const key = label.toLowerCase();
            const href = origLink.getAttribute('href') || '#';
            if (key === 'contact') {
                contactHref = href;
                return;
            }
            const li = document.createElement('li');
            const a = document.createElement('a');
            a.className = 'mobile-nav-link';
            a.href = href;
            if (origLink.classList.contains('active') || href.toLowerCase() === currentFile) {
                a.classList.add('is-current');
            }
            const enSpan = document.createElement('span');
            enSpan.className = 'mobile-nav-en';
            enSpan.textContent = label;
            const jaSpan = document.createElement('span');
            jaSpan.className = 'mobile-nav-ja';
            jaSpan.textContent = jaMap[key] || '';
            a.appendChild(enSpan);
            a.appendChild(jaSpan);
            li.appendChild(a);
            list.appendChild(li);
        });

        panel.appendChild(list);

        const cta = document.createElement('a');
        cta.className = 'mobile-nav-cta';
        cta.href = contactHref;
        const ctaEn = document.createElement('span');
        ctaEn.className = 'mobile-nav-cta-en';
        ctaEn.textContent = 'Contact';
        const ctaJa = document.createElement('span');
        ctaJa.className = 'mobile-nav-cta-ja';
        ctaJa.textContent = 'お問い合わせ ↗';
        cta.appendChild(ctaEn);
        cta.appendChild(ctaJa);
        panel.appendChild(cta);

        document.body.appendChild(backdrop);
        document.body.appendChild(panel);

        let isOpen = false;
        const syncHeaderHeight = () => {
            if (!siteHeader) return;
            const h = Math.round(siteHeader.getBoundingClientRect().height);
            if (h > 0) {
                document.documentElement.style.setProperty('--mobile-header-h', `${h}px`);
            }
        };

        const setOpen = (next, restoreFocus = false) => {
            isOpen = next;
            if (isOpen) syncHeaderHeight();
            menuToggle.classList.toggle('is-open', isOpen);
            backdrop.classList.toggle('is-open', isOpen);
            panel.classList.toggle('is-open', isOpen);
            document.body.classList.toggle('menu-open', isOpen);
            menuToggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
            menuToggle.setAttribute('aria-label', isOpen ? 'メニューを閉じる' : 'メニューを開く');
            panel.setAttribute('aria-hidden', isOpen ? 'false' : 'true');
            backdrop.setAttribute('aria-hidden', isOpen ? 'false' : 'true');
            if (typeof lenis !== 'undefined' && lenis) {
                if (isOpen) lenis.stop();
                else lenis.start();
            }
            if (!isOpen && restoreFocus) {
                menuToggle.focus();
            }
        };

        menuToggle.addEventListener('click', () => setOpen(!isOpen));
        menuToggle.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                setOpen(!isOpen);
            }
        });
        backdrop.addEventListener('click', () => setOpen(false, true));
        panel.querySelectorAll('a').forEach((link) => {
            link.addEventListener('click', () => setOpen(false));
        });
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && isOpen) {
                e.preventDefault();
                setOpen(false, true);
            }
        });
        desktopMql.addEventListener('change', (e) => {
            syncToggleA11y();
            if (e.matches && isOpen) setOpen(false);
        });
    }
});

function setupContactForm(form) {
    // 上限と文は受付（contact.php）と同じにする
    const CONTACT_LIMITS = { name: 100, company: 100, email: 254, message: 5000 };
    const TIMEOUT_MS = 20000;
    const FIELDS = ['name', 'company', 'email', 'category', 'message'];
    const EMAIL_LABEL = '[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?';
    const EMAIL_FORMAT = new RegExp(`^[a-zA-Z0-9.!#$%&'*+/=?^_\`{|}~-]+@${EMAIL_LABEL}(?:\\.${EMAIL_LABEL})+$`);
    const KEPT = '入力内容はこの画面に残っています。';
    const TWICE = '同じ内容が2回届いても問題ありません。';
    // 受付が「失敗」と答えた時だけ言い切る。答えが読めない時は、届いた可能性があるので言い切らない
    const NOTICES = {
        failed: ['送信できませんでした', `${KEPT}少し待ってからもう一度送信するか、お電話でご連絡ください。`],
        rate: ['送信できませんでした', `短い時間に送信が続いたため、今回は送信できませんでした。${KEPT}しばらく待ってからもう一度送信してください。お急ぎの方は、お電話でご連絡ください。`],
        timeout: ['送信できたか確認できませんでした', `時間がかかりすぎたため、確認できませんでした。${KEPT}もう一度送信するか、お電話でご連絡ください。${TWICE}`],
        unknown: ['送信できたか確認できませんでした', `${KEPT}通信の状態を確かめてもう一度送信するか、お電話でご連絡ください。${TWICE}`]
    };

    const button = form.querySelector('.submit-btn');
    const buttonText = button.querySelector('.btn-text');
    const status = form.querySelector('[data-form-status]');
    const live = form.querySelector('[data-form-live]');
    const field = (id) => form.querySelector(`#${id}`);
    const normalLabel = buttonText.textContent;
    let sending = false;

    // JSが動く時だけ独自の検査にする（動かない時はブラウザ標準の検査が残る）
    form.noValidate = true;

    const setSending = (on, label) => {
        sending = on;
        buttonText.textContent = label;
        if (on) {
            button.setAttribute('aria-disabled', 'true');
            form.setAttribute('aria-busy', 'true');
        } else {
            button.removeAttribute('aria-disabled');
            form.removeAttribute('aria-busy');
        }
        live.textContent = on ? '送信しています。このままお待ちください。' : '';
    };

    const setFieldError = (id, text) => {
        const error = form.querySelector(`#${id}-error`);
        error.textContent = text || '';
        error.hidden = !text;
        if (text) field(id).setAttribute('aria-invalid', 'true');
        else field(id).removeAttribute('aria-invalid');
    };

    const showFieldErrors = (errors) => {
        FIELDS.forEach((id) => setFieldError(id, errors[id]));
        const first = field(FIELDS.find((id) => errors[id]));
        live.textContent = 'まだ送信されていません。赤字の項目をご確認ください。';
        first.focus({ preventScroll: true });
        first.scrollIntoView({ block: 'center' });
    };

    const showNotice = ([heading, body]) => {
        const strong = document.createElement('strong');
        strong.textContent = heading;
        const text = document.createElement('div');
        text.textContent = body;
        const tel = document.createElement('a');
        tel.href = 'tel:0562513167';
        tel.textContent = '0562-51-3167';
        status.replaceChildren(strong, text, tel);
        status.hidden = false;
        status.focus({ preventScroll: true });
        status.scrollIntoView({ block: 'nearest' });
    };

    const validate = () => {
        const errors = {};
        const value = (id) => field(id).value.trim();
        const length = (text) => Array.from(text).length;
        if (!value('name')) errors.name = 'お名前を入力してください。';
        else if (length(value('name')) > CONTACT_LIMITS.name) errors.name = `お名前は${CONTACT_LIMITS.name}文字以内で入力してください。`;
        if (length(value('company')) > CONTACT_LIMITS.company) errors.company = `貴社名は${CONTACT_LIMITS.company}文字以内で入力してください。`;
        if (!value('email')) errors.email = 'メールアドレスを入力してください。';
        else if (value('email').length > CONTACT_LIMITS.email || !EMAIL_FORMAT.test(value('email'))) errors.email = 'メールアドレスの形をご確認ください（例：name@example.com）。';
        if (!value('category')) errors.category = 'お問い合わせ種別を選んでください。';
        const count = length(field('message').value);
        if (!value('message')) errors.message = 'お問い合わせ内容を入力してください。';
        else if (count > CONTACT_LIMITS.message) errors.message = `お問い合わせ内容は${CONTACT_LIMITS.message}文字以内で入力してください（今は${count}文字です）。`;
        return errors;
    };

    // 受付の答えを { ok } か { errors } か { notice } にする。JSONの ok:true 以外は成功にしない
    const send = async () => {
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
        try {
            const response = await fetch(form.getAttribute('action'), {
                method: 'POST',
                headers: { Accept: 'application/json' },
                body: new URLSearchParams(new FormData(form)),
                credentials: 'omit',
                redirect: 'error',
                signal: controller.signal
            });
            const result = await response.json();
            if (response.ok && result.ok === true) return { ok: true };
            if (response.ok || result.ok !== false) return { notice: NOTICES.unknown };
            if (result.errors && FIELDS.some((id) => result.errors[id])) return { errors: result.errors };
            return { notice: result.code === 'rate' ? NOTICES.rate : NOTICES.failed };
        } catch (error) {
            return { notice: controller.signal.aborted ? NOTICES.timeout : NOTICES.unknown };
        } finally {
            clearTimeout(timer);
        }
    };

    FIELDS.forEach((id) => {
        ['input', 'change'].forEach((type) => field(id).addEventListener(type, () => setFieldError(id, '')));
    });

    form.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (sending) return;
        status.hidden = true;
        live.textContent = '';
        const errors = validate();
        if (Object.keys(errors).length) {
            showFieldErrors(errors);
            return;
        }
        FIELDS.forEach((id) => setFieldError(id, ''));

        setSending(true, '送信中…');
        const result = await send();
        if (result.ok) {
            window.location.assign(form.getAttribute('data-thanks'));
            return;
        }
        setSending(false, 'もう一度送信する');
        if (result.errors) showFieldErrors(result.errors);
        else showNotice(result.notice);
    });

    // 完了ページから「戻る」で復元された時に、送信中のまま固まらないようにする
    window.addEventListener('pageshow', (event) => {
        if (event.persisted) setSending(false, normalLabel);
    });
}
