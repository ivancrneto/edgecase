/**
 * EdgeCase Shared Frontend Utilities
 *
 * Loaded globally via base.html BEFORE page-specific scripts.
 * Consolidates helpers that were previously copy-pasted across files
 * (see CODE_REVIEW.md L10). Plain script (no modules) — functions are
 * global, matching the rest of the frontend.
 */

// ============================================================
// TRANSLATION
//
// The English text is the key; English is also the answer when there is no
// translation. base.html sets window.TRANSLATIONS, null in English. The result
// is plain text: use escapeHtml() before putting it in innerHTML.
// Call these outside backtick strings, where tools/translations.py can't see them.
// ============================================================

function _fillText(text, values) {
    if (!values) return text;   // so a plain "%" is left alone
    return text.replace(/%(?:\((\w+)\)s|%)/g, (match, name) => name ? values[name] : '%');
}

/** t('Hello %(name)s', {name: 'Ana'}) */
function t(text, values) {
    const found = window.TRANSLATIONS && window.TRANSLATIONS[text];
    return _fillText(found || text, values);
}

/** tn('%(n)s file', '%(n)s files', count, {n: count}) */
function tn(singular, plural, n, values) {
    const found = window.TRANSLATIONS && window.TRANSLATIONS[singular];
    // Portuguese counts 0 as singular; a language with another rule needs its own here.
    const text = Array.isArray(found) ? found[n > 1 ? 1 : 0] : (n === 1 ? singular : plural);
    return _fillText(text, values);
}

/** 1234.50, or 1.234,50 */
function decimalText(number, places = 2) {
    const text = number.toFixed(places);
    if (document.documentElement.lang === 'en') return text;
    const [whole, cents] = text.split('.');
    return whole.replace(/\B(?=(\d{3})+$)/g, '.') + (cents ? ',' + cents : '');
}

/** An amount to show, as core/money.py's show_money: $1234.50, or R$ 1.234,50 */
function money(amount) {
    if (document.documentElement.lang === 'en') return window.CURRENCY_SYMBOL + decimalText(amount);
    const text = decimalText(Math.abs(amount));
    return (amount < 0 && /[1-9]/.test(text) ? '-' : '') + window.CURRENCY_SYMBOL + '\u00a0' + text;
}

// ============================================================
// HTML ESCAPING
// ============================================================

/**
 * Escape a string for safe interpolation into innerHTML.
 * @param {string} text - Untrusted text
 * @returns {string} HTML-escaped text ('' for null/undefined/empty)
 */
function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// ============================================================
// DOUBLE-SUBMIT PROTECTION
// ============================================================

/**
 * Resolve the button that triggered the currently-dispatching event.
 * Works inside functions invoked from inline onclick="..." handlers
 * without changing the template markup.
 * @returns {HTMLButtonElement|null}
 */
function resolveEventButton() {
    const evt = window.event;
    if (evt && evt.target && typeof evt.target.closest === 'function') {
        return evt.target.closest('button');
    }
    return null;
}

/**
 * Disable a button while an async operation is pending, then restore it.
 * Mirrors the disable + spinner + restore pattern used by backups.js /
 * settings.js (see CODE_REVIEW.md L6 — double-submit protection).
 *
 * @param {HTMLButtonElement|null} btn - Trigger button (null-safe: just runs fn)
 * @param {Function} asyncFn - Function returning a Promise (the fetch chain)
 * @param {string} [pendingText] - Optional label shown with a spinner while
 *     pending; omit for icon-only buttons (they are just disabled).
 * @returns {Promise} Resolves with asyncFn's result
 */
async function withButtonDisabled(btn, asyncFn, pendingText) {
    if (!btn) return asyncFn();
    if (btn.disabled) return; // Already pending — swallow duplicate click
    const originalHtml = btn.innerHTML;
    btn.disabled = true;
    if (pendingText) {
        btn.innerHTML = '<i data-lucide="loader" class="icon-sm icon-inline btn-spinner"></i> '
            + escapeHtml(pendingText);
        if (typeof lucide !== 'undefined') lucide.createIcons();
    }
    try {
        return await asyncFn();
    } finally {
        btn.disabled = false;
        btn.innerHTML = originalHtml;
        if (pendingText && typeof lucide !== 'undefined') lucide.createIcons();
    }
}

// ============================================================
// TEXTAREA AUTO-RESIZE
// ============================================================

/**
 * Auto-resize a textarea to fit its content up to maxHeight,
 * showing a scrollbar beyond that.
 * @param {HTMLTextAreaElement} textarea - The textarea to resize
 * @param {number} [maxHeight=600] - Maximum height in pixels
 */
function autoResizeTextarea(textarea, maxHeight = 600) {
    if (!textarea) return;
    // Reset height to auto to get the correct scrollHeight
    textarea.style.height = 'auto';
    const newHeight = Math.min(textarea.scrollHeight, maxHeight);
    textarea.style.height = newHeight + 'px';
    textarea.style.overflowY = textarea.scrollHeight > maxHeight ? 'scroll' : 'hidden';
}

// ============================================================
// TYPED AMOUNTS
//
// Outside English, amount fields show and accept a decimal comma. Only what
// the user sees changes: input.value still reads and takes "1234.50", and so
// does what the form sends, so no other script has to know.
// ============================================================

/**
 * @param {string} typed
 * @param {boolean} [isRate] - A percentage: no thousands, no negative
 * @returns {string|null} The number with a dot, '' when blank, null when it isn't one
 */
function readAmount(typed, isRate) {
    const text = typed.trim();
    if (!text) return '';
    // 1.234 is a thousand, but 0.500 is refused: it could mean either
    const thousands = /^-?[1-9]\d{0,2}(\.\d{3})+(,\d{0,2})?$/;
    const plain = isRate ? /^(\d+([.,]\d*)?|[.,]\d+)$/ : /^-?(\d+([.,]\d{0,2})?|[.,]\d{1,2})$/;
    const number = !isRate && thousands.test(text) ? text.replace(/\./g, '')
        : plain.test(text) ? text : null;
    return number && number.replace(',', '.').replace(/\.$/, '');
}

/** Set up the amount fields under `root`. Call again for fields added later. */
function localizeAmounts(root = document) {
    if (document.documentElement.lang === 'en') return;
    const shown = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
    const withComma = (number) => String(number).replace('.', ',');

    root.querySelectorAll('input[step="0.01"]').forEach((input) => {
        const read = () => readAmount(shown.get.call(input), 'rate' in input.dataset);
        const check = () => {
            const number = read();
            let problem = '';
            if (number === null) problem = t('Enter an amount such as 150.50.');
            else if (number && input.min && Number(number) < Number(input.min)) problem = t('The lowest value is %(value)s.', {value: withComma(input.min)});
            else if (number && input.max && Number(number) > Number(input.max)) problem = t('The highest value is %(value)s.', {value: withComma(input.max)});
            input.setCustomValidity(problem);
        };
        const original = input.value;
        input.type = 'text';        // pages already say so; rows added by scripts don't
        input.classList.add('amount');      // the stylesheets' type="number" rules
        if (input.min) input.inputMode = 'decimal';     // that keyboard has no minus sign
        if (input.placeholder) input.placeholder = withComma(input.placeholder);
        Object.defineProperty(input, 'value', {
            get: () => read() ?? '',
            set: (number) => { shown.set.call(input, withComma(number)); check(); },
        });
        if (original === input.defaultValue) input.value = original;
        else check();       // typed before, and put back by the browser
        input.addEventListener('input', check);
        // An unreadable amount goes as typed, for the server to refuse
        if (input.form) input.form.addEventListener('formdata', (event) => {
            if (event.formData.has(input.name)) {
                const number = read() ?? shown.get.call(input);
                // Forms show rates with two decimals, so that is what is saved
                event.formData.set(input.name, 'rate' in input.dataset && Number(number) ? Number(number).toFixed(2) : number);
            }
        });
    });
}

// ============================================================
// THREE-WAY FEE CALCULATION
// ============================================================

/**
 * Round to cents, half away from zero, the same as core/money.py.
 * toFixed() rounds the binary value, so 100.50 + 13% (113.565) came out as
 * 113.56. Fourteen digits is where the amount as typed comes back.
 * @param {number} amount
 * @returns {number}
 */
function roundCents(amount) {
    const cents = Number((Math.abs(amount) * 100).toPrecision(14));
    return Math.sign(amount) * Math.round(cents) / 100;
}

/**
 * Three-way fee calculation: editing base or tax recomputes the total;
 * editing the total back-computes the base.
 * @param {HTMLInputElement} baseInput - Base fee input
 * @param {HTMLInputElement} taxInput - Tax rate (%) input
 * @param {HTMLInputElement} totalInput - Total fee input
 * @param {string} changedField - Which field was changed: 'base', 'tax', or 'total'
 * @returns {number|null} The resulting total, or null if changedField was unrecognized
 */
function calculateThreeWayFee(baseInput, taxInput, totalInput, changedField) {
    const base = parseFloat(baseInput.value) || 0;
    const taxRate = parseFloat(taxInput.value) || 0;
    const total = parseFloat(totalInput.value) || 0;

    if (changedField === 'base' || changedField === 'tax') {
        const calculatedTotal = roundCents(base * (1 + taxRate / 100));
        totalInput.value = calculatedTotal.toFixed(2);
        return calculatedTotal;
    } else if (changedField === 'total') {
        const calculatedBase = roundCents(taxRate > 0 ? total / (1 + taxRate / 100) : total);
        baseInput.value = calculatedBase.toFixed(2);
        return total;
    }
    return null;
}

// ============================================================
// COLOR PALETTE (client type badges and cards)
// ============================================================

const COLOR_PALETTE = {
    green:  { name: 'Green',  bg: '#D1F0E8', badge: '#00AA88', text: '#1F2937' },
    blue:   { name: 'Blue',   bg: '#DBEAFE', badge: '#3B82F6', text: '#1F2937' },
    purple: { name: 'Purple', bg: '#E9D5FF', badge: '#A855F7', text: '#1F2937' },
    pink:   { name: 'Pink',   bg: '#FCE7F3', badge: '#EC4899', text: '#1F2937' },
    yellow: { name: 'Yellow', bg: '#FEF3C7', badge: '#F59E0B', text: '#1F2937' },
    orange: { name: 'Orange', bg: '#FFEDD5', badge: '#F97316', text: '#1F2937' },
    teal:   { name: 'Teal',   bg: '#CCFBF1', badge: '#14B8A6', text: '#1F2937' },
    gray:   { name: 'Gray',   bg: '#F3F4F6', badge: '#6B7280', text: '#1F2937' }
};

/**
 * Get color scheme for a given color key
 * @param {string} colorKey - Key from COLOR_PALETTE
 * @returns {Object} Color scheme with bg, badge, and text colors
 */
function getColors(colorKey) {
    return COLOR_PALETTE[colorKey] || COLOR_PALETTE.green;
}


// ============================================================================
// In-app dialogs
//
// EdgeCase does not use the browser's showMessage()/confirm(): they look foreign,
// block the page, and behave differently in the desktop shell. These two
// build a modal in the app's own style on demand, so any page that loads
// this file can use them without carrying markup. Text goes in through
// textContent, never innerHTML. tests/test_no_browser_dialogs.py keeps the
// browser versions from coming back.
// ============================================================================

function _appDialog(message, title, buttons) {
    return new Promise(function (resolve) {
        const overlay = document.createElement('div');
        overlay.className = 'modal active app-dialog';
        overlay.setAttribute('role', 'dialog');
        overlay.setAttribute('aria-modal', 'true');

        const box = document.createElement('div');
        box.className = 'modal-content unsaved-changes-modal-content';

        if (title) {
            const heading = document.createElement('h3');
            heading.textContent = title;
            box.appendChild(heading);
        }

        const text = document.createElement('p');
        text.style.whiteSpace = 'pre-line';
        text.textContent = message;
        box.appendChild(text);

        const actions = document.createElement('div');
        actions.className = 'unsaved-changes-modal-actions';

        function close(value) {
            document.removeEventListener('keydown', onKey, true);
            overlay.remove();
            resolve(value);
        }
        function onKey(event) {
            if (event.key === 'Escape') {
                event.preventDefault();
                close(buttons[0].value);
            }
        }

        buttons.forEach(function (spec) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = spec.primary ? 'btn' : 'btn btn-secondary';
            button.textContent = spec.label;
            button.addEventListener('click', function () { close(spec.value); });
            actions.appendChild(button);
            if (spec.primary) setTimeout(function () { button.focus(); }, 0);
        });

        box.appendChild(actions);
        overlay.appendChild(box);
        document.addEventListener('keydown', onKey, true);
        document.body.appendChild(overlay);
    });
}

/**
 * Show a message with an OK button. Returns a Promise that resolves when
 * it is dismissed — chain on it for anything that must wait (a redirect).
 */
function showMessage(message, title) {
    return _appDialog(String(message), title || '',
                      [{ label: 'OK', value: undefined, primary: true }]);
}

/**
 * Ask a yes/no question. Resolves true if confirmed, false otherwise
 * (Cancel, or Escape).
 */
function confirmDialog(message, options) {
    options = options || {};
    return _appDialog(String(message), options.title || '', [
        { label: options.cancelLabel || t('Cancel'), value: false },
        { label: options.confirmLabel || 'OK', value: true, primary: true },
    ]);
}

/**
 * For <form onsubmit="return confirmSubmit(this, '...')">: holds the
 * submission until the question is answered.
 */
function confirmSubmit(form, message, options) {
    confirmDialog(message, options).then(function (ok) {
        if (ok) form.submit();   // submit() does not re-fire onsubmit
    });
    return false;
}
