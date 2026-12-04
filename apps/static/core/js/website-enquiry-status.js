(() => {
    const receipt = document.querySelector('[data-verification-status-url]');
    if (!receipt) return;

    const pollUntil = Date.now() + 10 * 60 * 1000;
    let checking = false;
    let verified = false;

    async function checkStatus() {
        if (document.hidden || checking || verified) return;

        checking = true;
        try {
            const response = await fetch(receipt.dataset.verificationStatusUrl, {
                cache: 'no-store',
                credentials: 'same-origin',
            });
            if (response.ok && (await response.json()).verified === true) {
                verified = true;
                window.location.reload();
            }
        } catch {
            // Retry if the connection drops while the visitor is checking their email.
        } finally {
            checking = false;
        }
    }

    const timer = window.setInterval(() => {
        if (verified || Date.now() >= pollUntil) {
            window.clearInterval(timer);
            return;
        }
        checkStatus();
    }, 10000);

    document.addEventListener('visibilitychange', checkStatus);
    window.addEventListener('pageshow', checkStatus);
})();
