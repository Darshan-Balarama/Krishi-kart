document.addEventListener('DOMContentLoaded', () => {
  // Persistent site-wide dark/light theme. Dark is the default.
  const themeButton = document.getElementById('themeToggle');
  const root = document.documentElement;
  const applyTheme = theme => {
    root.dataset.theme = theme;
    const isDark = theme === 'dark';
    if (themeButton) {
      themeButton.innerHTML = isDark
        ? '<span class="theme-icon" aria-hidden="true">☀</span><span class="theme-label">Light mode</span>'
        : '<span class="theme-icon" aria-hidden="true">☾</span><span class="theme-label">Dark mode</span>';
      themeButton.setAttribute('aria-label', isDark ? 'Switch to light theme' : 'Switch to dark theme');
      themeButton.title = isDark ? 'Switch to light theme' : 'Switch to dark theme';
    }
    const metaTheme = document.querySelector('meta[name="theme-color"]');
    if (metaTheme) metaTheme.content = isDark ? '#0d171c' : '#ffffff';
  };
  let currentTheme = root.dataset.theme || 'dark';
  applyTheme(currentTheme);
  themeButton?.addEventListener('click', () => {
    currentTheme = currentTheme === 'dark' ? 'light' : 'dark';
    applyTheme(currentTheme);
    try { localStorage.setItem('krishikart-theme', currentTheme); } catch (e) { /* storage may be unavailable */ }
  });
  // Accessible profile dropdown menu.
  const profileMenu = document.getElementById('profileMenu');
  const profileTrigger = document.getElementById('profileTrigger');
  const profileDropdown = document.getElementById('profileDropdown');
  const closeProfileMenu = () => {
    if (!profileMenu || !profileTrigger || !profileDropdown) return;
    profileMenu.classList.remove('is-open');
    profileTrigger.setAttribute('aria-expanded', 'false');
    profileDropdown.hidden = true;
  };
  profileTrigger?.addEventListener('click', () => {
    const opening = profileDropdown.hidden;
    profileDropdown.hidden = !opening;
    profileMenu.classList.toggle('is-open', opening);
    profileTrigger.setAttribute('aria-expanded', String(opening));
  });
  document.addEventListener('click', event => {
    if (profileMenu && !profileMenu.contains(event.target)) closeProfileMenu();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') closeProfileMenu();
  });

  const menuButton = document.querySelector('.menu-toggle');
  const navigation = document.querySelector('.main-nav');
  if (menuButton && navigation) {
    menuButton.addEventListener('click', () => {
      const isOpen = navigation.classList.toggle('open');
      menuButton.setAttribute('aria-expanded', String(isOpen));
      menuButton.textContent = isOpen ? '×' : '☰';
    });
  }

  // Single purchase workspace: switch between direct order and price offer.
  const tradeTabs = document.querySelectorAll('[data-trade-tab]');
  const tradePanels = document.querySelectorAll('[data-trade-panel]');
  const tradeKicker = document.getElementById('tradePanelKicker');
  const tradeTitle = document.getElementById('tradePanelTitle');
  const tradeDescription = document.getElementById('tradePanelDescription');
  const tradeCopy = {
    purchase: ['DIRECT PURCHASE', 'Place an order', 'Confirm the quantity and fulfilment method to buy at the listed price.'],
    negotiate: ['PRICE NEGOTIATION', 'Make a price offer', 'Suggest your price and send a message directly to the farmer.']
  };
  tradeTabs.forEach(tab => tab.addEventListener('click', () => {
    const selected = tab.dataset.tradeTab;
    tradeTabs.forEach(item => {
      const active = item === tab;
      item.classList.toggle('is-active', active);
      item.setAttribute('aria-selected', String(active));
    });
    tradePanels.forEach(panel => {
      const active = panel.dataset.tradePanel === selected;
      panel.hidden = !active;
      panel.classList.toggle('is-active', active);
    });
    const copy = tradeCopy[selected];
    if (copy && tradeKicker && tradeTitle && tradeDescription) {
      tradeKicker.textContent = copy[0]; tradeTitle.textContent = copy[1]; tradeDescription.textContent = copy[2];
    }
  }));

  // Show address and phone only when the buyer selects home delivery.
  document.querySelectorAll('.delivery-method').forEach(select => {
    const form = select.closest('form');
    const fields = form?.querySelector('.delivery-fields');
    const address = fields?.querySelector('[name="delivery_address"]');
    const phone = fields?.querySelector('[name="contact_phone"]');
    const updateDeliveryFields = () => {
      const needsDelivery = select.value.toLowerCase() === 'delivery';
      if (fields) fields.hidden = !needsDelivery;
      if (address) address.required = needsDelivery;
      if (phone) phone.required = needsDelivery;
    };
    select.addEventListener('change', updateDeliveryFields);
    updateDeliveryFields();
  });

  document.querySelectorAll('.flash-close').forEach(button => {
    button.addEventListener('click', () => button.closest('.flash')?.remove());
  });

  document.querySelectorAll('form').forEach(form => {
    form.addEventListener('submit', event => {
      if (form.dataset.confirm && !window.confirm(form.dataset.confirm)) {
        event.preventDefault();
        return;
      }
      const button = form.querySelector('button[type="submit"],button:not([type])');
      if (button && !button.disabled) {
        button.dataset.originalText = button.innerHTML;
        button.disabled = true;
        button.classList.add('is-submitting');
        button.innerHTML = '<span class="submit-spinner" aria-hidden="true"></span> Submitting…';
      }
    });
  });
  // Restore submit controls if navigation is cancelled or the browser returns via back/forward cache.
  window.addEventListener('pageshow', () => {
    document.querySelectorAll('form button.is-submitting').forEach(button => {
      button.disabled = false;
      button.classList.remove('is-submitting');
      if (button.dataset.originalText) button.innerHTML = button.dataset.originalText;
    });
  });
});

// Combined purchase / negotiation form: price decides between instant order and offer.
document.addEventListener('DOMContentLoaded', () => {
  const f = document.getElementById('tradeForm'); if (!f) return;
  const listed = parseFloat(f.dataset.listed), unit = f.dataset.unit;
  const qty = f.querySelector('#tQty'), price = f.querySelector('#tPrice'), mode = f.querySelector('#tMode'), txt = f.querySelector('#tModeText'), total = f.querySelector('#tTotal'), btn = f.querySelector('#tBtn'), btnText = f.querySelector('#tBtnText'), hint = f.querySelector('#tHint'), msg = f.querySelector('#tMsgWrap'), method = f.querySelector('.delivery-method');
  const inr = n => '₹' + n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const update = () => {
    const p = parseFloat(price.value), q = parseFloat(qty.value) || 0;
    total.textContent = inr(q * (isNaN(p) ? listed : p));
    let m = 'order';
    if (isNaN(p) || p <= 0) m = 'invalid'; else if (Math.abs(p - listed) >= 0.005) m = 'offer';
    mode.dataset.mode = m; btn.classList.toggle('is-offer', m === 'offer'); msg.hidden = m !== 'offer';
    const del = method.value === 'Delivery'; f.querySelector('.delivery-fields').hidden = !del || m === 'offer';
    if (m === 'offer') { const d = ((listed - p) / listed * 100); txt.textContent = p < listed ? `Offer ${Math.abs(d).toFixed(1)}% below listed price — the farmer will review it.` : 'Offer above listed price — the farmer will review it.'; btnText.textContent = 'Send price offer'; hint.textContent = 'You can order after the farmer accepts. Delivery details are collected then.'; }
    else if (m === 'invalid') { txt.textContent = 'Enter a valid price.'; }
    else { txt.textContent = 'Listed price — this will place an order.'; btnText.textContent = 'Place order'; hint.textContent = 'Keep the price as listed to buy now.'; }
    f.querySelectorAll('.delivery-fields [name]').forEach(i => i.required = del && m === 'order');
  };
  [qty, price].forEach(i => i.addEventListener('input', update)); method.addEventListener('change', update); update();
});
