// FileBrowser Multi-Page PDF Viewer Enhancer
(function() {
    if (window.__fb_pdf_enhancer_loaded) return;
    window.__fb_pdf_enhancer_loaded = true;

    // Styles for Multi-Page PDF Viewer & Header Buttons
    const style = document.createElement('style');
    style.innerHTML = `
        .fb-pdf-btn {
            background: #1a73e8;
            color: #ffffff !important;
            padding: 6px 14px;
            border-radius: 4px;
            font-size: 0.85rem;
            font-weight: 600;
            text-decoration: none;
            display: inline-flex;
            align-items: center;
            gap: 6px;
            margin-right: 12px;
            box-shadow: 0 2px 6px rgba(0,0,0,0.4);
            transition: all 0.2s ease;
            cursor: pointer;
            border: none;
            z-index: 1010;
        }
        .fb-pdf-btn:hover {
            background: #1557b0;
            transform: translateY(-1px);
        }
        .fb-pdf-iframe {
            position: absolute;
            top: 4em;
            left: 0;
            right: 0;
            bottom: 0;
            width: 100%;
            height: calc(100% - 4em);
            border: none;
            z-index: 1000;
            background: #18191c;
        }
    `;
    document.head.appendChild(style);

    let currentPdfUrl = null;

    // Monitor DOM for FileBrowser Previewer mounting a PDF
    const observer = new MutationObserver(() => {
        const previewer = document.getElementById('previewer');
        if (!previewer) {
            currentPdfUrl = null;
            return;
        }

        // Look for <object class="pdf">
        const pdfObj = previewer.querySelector('object.pdf');
        if (!pdfObj) return;

        const pdfUrl = pdfObj.getAttribute('data');
        if (!pdfUrl || pdfUrl === currentPdfUrl) return;
        currentPdfUrl = pdfUrl;

        console.log('📄 [FileBrowser PDF Enhancer] PDF detected:', pdfUrl);

        // Derive viewer link
        const viewerUrl = '/pdf-viewer?url=' + encodeURIComponent(pdfUrl);

        // 1. Add "Tüm Sayfaları Aç (Yeni Sekme)" Button in Header
        const header = previewer.querySelector('header');
        if (header && !header.querySelector('#fb-pdf-fullscreen-btn')) {
            const btnWrap = document.createElement('div');
            btnWrap.style.display = 'inline-flex';
            btnWrap.style.alignItems = 'center';
            btnWrap.style.marginLeft = 'auto';

            btnWrap.innerHTML = `
                <a id="fb-pdf-fullscreen-btn" class="fb-pdf-btn" href="${viewerUrl}" target="_blank" title="Tüm sayfaları tam ekran sekmede incele">
                    <span>📄 Tüm Sayfaları Aç (Yeni Sekme)</span>
                </a>
            `;
            header.insertBefore(btnWrap, header.firstChild);
        }

        // 2. Replace static 1-page <object> with embedded Multi-Page /pdf-viewer <iframe>
        let existingIframe = previewer.querySelector('.fb-pdf-iframe');
        if (!existingIframe) {
            existingIframe = document.createElement('iframe');
            existingIframe.className = 'fb-pdf-iframe';
            existingIframe.allowFullscreen = true;
            pdfObj.parentElement.appendChild(existingIframe);
        }
        existingIframe.src = viewerUrl;
        pdfObj.style.display = 'none'; // Hide native single-page object
    });

    observer.observe(document.body, { childList: true, subtree: true });
})();
