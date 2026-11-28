const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
const fmt = n => new Intl.NumberFormat('ru-RU').format(Math.round(n));
const rub = n => `${fmt(n)} ₽`;
const scrollToEl = el => el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'start' });

// ——— Услуги и цены (работа, легковой автомобиль) ———
const ICONS = {
  oil: '<path d="M12 3s-6 7-6 11a6 6 0 0 0 12 0c0-4-6-11-6-11z"/><path d="M9.5 14.5a2.5 2.5 0 0 0 2.5 2.5"/>',
  pulse: '<path d="M3 12h4l2-5 4 10 2-5h6"/>',
  disc: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="2.5"/><path d="M12 3v3M21 12h-3M12 21v-3M3 12h3"/>',
  spring: '<path d="M8 3h8M8 21h8M8 6l8 2-8 2 8 2-8 2 8 2-8 2"/>',
  wheel: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="M12 8V3M15.5 14l4.3 2.5M8.5 14l-4.3 2.5"/>',
  engine: '<path d="M4 10h3l2-3h6v3h3l2 2v5h-2v2h-4l-2-2H7l-1-2H4z"/>',
  snow: '<path d="M12 2v20M4 7l16 10M20 7L4 17M9 4l3 3 3-3M9 20l3-3 3 3"/>',
  bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
};
const GROUPS = [
  { id: 'to', name: 'Техобслуживание', icon: 'oil', items: [['Замена масла и фильтра', 1500, 0.5], ['ТО по регламенту производителя', 4500, 2], ['Замена воздушного и салонного фильтров', 800, 0.5]] },
  { id: 'diag', name: 'Диагностика', icon: 'pulse', note: '0 ₽ при ремонте', items: [['Компьютерная диагностика', 1500, 0.5], ['Диагностика подвески', 800, 0.5], ['Осмотр перед покупкой авто', 3500, 1.5]] },
  { id: 'brakes', name: 'Тормоза', icon: 'disc', items: [['Замена колодок, одна ось', 1800, 1], ['Замена дисков и колодок, одна ось', 3500, 1.5], ['Замена тормозной жидкости', 1500, 0.7]] },
  { id: 'susp', name: 'Подвеска', icon: 'spring', items: [['Замена амортизаторов, пара', 4500, 2], ['Замена рычага', 2500, 1.2], ['Замена стоек стабилизатора, пара', 1200, 0.6]] },
  { id: 'tires', name: 'Шины и колёса', icon: 'wheel', items: [['Шиномонтаж комплекта до R17', 3000, 1], ['Развал-схождение', 2500, 1], ['Сезонное хранение шин', 3500, 0]] },
  { id: 'engine', name: 'Двигатель', icon: 'engine', items: [['Замена ремня ГРМ с роликами', 9000, 4], ['Замена свечей зажигания', 1500, 0.7], ['Чистка дроссельной заслонки', 1800, 0.8]] },
  { id: 'ac', name: 'Кондиционер', icon: 'snow', items: [['Заправка кондиционера', 3000, 1], ['Антибактериальная обработка', 1800, 0.5]] },
  { id: 'electric', name: 'Электрика', icon: 'bolt', items: [['Диагностика электрики', 1500, 1], ['Замена аккумулятора', 600, 0.3], ['Регулировка и замена фар', 900, 0.5]] },
];
const svg = name => `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;

// ——— Шапка и меню ———
const header = document.getElementById('header');
const onScroll = () => header.classList.toggle('is-scrolled', scrollY > 10);
addEventListener('scroll', onScroll, { passive: true });
onScroll();
const burger = document.getElementById('burger');
const nav = document.getElementById('nav');
function setMenu(open) {
  nav.classList.toggle('is-open', open);
  burger.classList.toggle('is-open', open);
  burger.setAttribute('aria-expanded', open);
  burger.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
}
burger.addEventListener('click', () => setMenu(!nav.classList.contains('is-open')));
nav.querySelectorAll('a').forEach(a => a.addEventListener('click', () => setMenu(false)));
document.addEventListener('keydown', e => { if (e.key === 'Escape') setMenu(false); });
document.addEventListener('click', e => { if (nav.classList.contains('is-open') && !header.contains(e.target)) setMenu(false); });
const navLinks = [...nav.querySelectorAll('a')];
const spy = new IntersectionObserver(entries => entries.forEach(e => {
  if (e.isIntersecting) navLinks.forEach(a => a.classList.toggle('is-current', a.getAttribute('href') === '#' + e.target.id));
}), { rootMargin: '-45% 0px -50% 0px' });
document.querySelectorAll('.hero, section[id]').forEach(s => spy.observe(s));

// ——— Карточки услуг ———
const grid = document.getElementById('servicesGrid');
grid.innerHTML = GROUPS.map(g => `
  <button class="service" data-group="${g.id}">
    <span class="service__icon">${svg(g.icon)}</span>
    <h3>${g.name}</h3>
    <p class="service__items">${g.items.map(i => i[0]).join(' · ')}</p>
    <span class="service__foot">
      <span class="service__price">${g.note || 'от ' + rub(Math.min(...g.items.map(i => i[1])))}</span>
      <span class="service__add">В расчёт</span>
    </span>
  </button>`).join('');

// ——— Калькулятор ———
const groupsEl = document.getElementById('calcGroups');
groupsEl.innerHTML = GROUPS.map(g => `
  <fieldset class="group" id="g-${g.id}">
    <h3>${g.name}</h3>
    ${g.items.map(([name, price, h], i) => `
      <label class="opt">
        <input type="checkbox" data-name="${name}" data-price="${price}" data-hours="${h}">
        <span class="opt__name">${name}</span>
        <span class="opt__meta"><b data-base="${price}">${rub(price)}</b><small>${h ? hoursText(h) : 'на сезон'}</small></span>
      </label>`).join('')}
  </fieldset>`).join('');

function hoursText(h) {
  if (h >= 8) return '1–2 дня';
  const n = Math.round(h * 10) / 10;
  return `${String(n).replace('.', ',')} ч`;
}

let k = 1;
const carClass = document.getElementById('carClass');
const listEl = document.getElementById('summaryList');
const sumPrice = document.getElementById('sumPrice');
const sumTime = document.getElementById('sumTime');
const sumClear = document.getElementById('sumClear');
const checks = () => [...groupsEl.querySelectorAll('input:checked')];

function updateCalc() {
  // цены в списке пересчитываются под тип авто
  groupsEl.querySelectorAll('b[data-base]').forEach(b => b.textContent = rub(Math.round(b.dataset.base * k / 50) * 50));
  const sel = checks();
  const price = sel.reduce((s, c) => s + Math.round(c.dataset.price * k / 50) * 50, 0);
  const hours = sel.reduce((s, c) => s + +c.dataset.hours, 0);
  listEl.innerHTML = sel.map(c => `<li><span>${c.dataset.name}</span><span>${rub(Math.round(c.dataset.price * k / 50) * 50)}</span></li>`).join('');
  document.getElementById('summaryEmpty').hidden = sel.length > 0;
  sumClear.hidden = sel.length === 0;
  const prev = sumPrice.textContent;
  sumPrice.textContent = rub(price);
  sumTime.textContent = sel.length ? (hours ? '≈ ' + hoursText(hours) : 'в день визита') : '—';
  if (prev !== sumPrice.textContent && !reduceMotion) { sumPrice.classList.remove('bump'); void sumPrice.offsetWidth; sumPrice.classList.add('bump'); }
  // На телефоне итог виден в нижней панели, пока отмечаешь работы
  document.getElementById('mobileCtaBtn').textContent = sel.length ? `Записаться · ${rub(price)}` : 'Записаться на ремонт';
}
groupsEl.addEventListener('change', updateCalc);
carClass.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  carClass.querySelectorAll('button').forEach(x => { x.classList.toggle('is-active', x === b); x.setAttribute('aria-checked', x === b); });
  k = +b.dataset.k; updateCalc();
});
sumClear.addEventListener('click', () => { checks().forEach(c => c.checked = false); updateCalc(); });

// Клик по карточке услуги → основная работа группы в расчёт
grid.addEventListener('click', e => {
  const card = e.target.closest('.service'); if (!card) return;
  const group = document.getElementById('g-' + card.dataset.group);
  const first = group.querySelector('input');
  if (!group.querySelector('input:checked')) first.checked = true;
  updateCalc();
  scrollToEl(group);
  group.classList.remove('is-flash'); void group.offsetWidth; group.classList.add('is-flash');
});
updateCalc();

// ——— Статус ремонта (демо) ———
const ORDERS = {
  '2417': { car: 'Kia Rio, 2019', job: 'Замена передних колодок и дисков', master: 'Алексей К.', eta: 'сегодня к 17:30', total: '9 800 ₽', now: 3,
    stages: [['Автомобиль принят', '10:05 · акт осмотра отправлен в Telegram'], ['Диагностика', '10:40 · износ дисков 2,1 мм, 3 фото'], ['Смета согласована', '11:15 · вы подтвердили по телефону'], ['Ремонт', 'идёт сейчас · отправлено видео снятия суппорта'], ['Контроль качества', 'проверочная поездка с мастером'], ['Готов к выдаче', '']] },
  '3108': { car: 'Toyota RAV4, 2021', job: 'ТО-60 000 по регламенту', master: 'Игорь С.', eta: 'готов', total: '14 200 ₽', now: 6,
    stages: [['Автомобиль принят', 'вчера, 9:30'], ['Диагностика', 'вчера, 10:10 · замечаний нет'], ['Смета согласована', 'вчера, 10:20'], ['Ремонт', 'вчера, 13:45 · фото замены фильтров'], ['Контроль качества', 'вчера, 14:30'], ['Готов к выдаче', 'ждём вас до 21:00']] },
};
const statusForm = document.getElementById('statusForm');
const orderNo = document.getElementById('orderNo');
const card = document.getElementById('statusCard');
function showOrder(no) {
  const o = ORDERS[no];
  if (!o) {
    card.innerHTML = `<div class="order order--missing"><p><b>Заказ №${no.replace(/[<>&]/g, '')} не найден.</b></p><p>Проверьте номер в SMS или позвоните нам — подскажем.</p></div>`;
    return;
  }
  const ready = o.now >= o.stages.length;
  card.innerHTML = `
    <div class="order">
      <div class="order__head">
        <div><span class="mono">Заказ №${no}</span><h3>${o.car}</h3><p class="muted">${o.job}</p></div>
        <span class="pill ${ready ? 'pill--done' : ''}">${ready ? 'Готов' : 'В работе'}</span>
      </div>
      <ol class="stages">${o.stages.map(([t, s], i) => `<li class="${i < o.now ? 'done' : i === o.now ? 'now' : ''}">${t}${s ? `<small>${s}</small>` : ''}</li>`).join('')}</ol>
      <div class="order__foot"><span>Мастер: <b>${o.master}</b></span><span>Готовность: <b>${o.eta}</b></span><span>Сумма: <b>${o.total}</b></span></div>
    </div>`;
}
statusForm.addEventListener('submit', e => {
  e.preventDefault();
  const no = orderNo.value.replace(/\D/g, '');
  if (!no) { orderNo.focus(); return; }
  showOrder(no);
});
orderNo.addEventListener('input', () => { orderNo.value = orderNo.value.replace(/\D/g, ''); });
document.querySelectorAll('[data-demo]').forEach(b => b.addEventListener('click', () => { orderNo.value = b.dataset.demo; showOrder(b.dataset.demo); }));

// ——— Онлайн-запись: дни и слоты ———
const daysEl = document.getElementById('days');
const slotsEl = document.getElementById('slots');
const DOW = ['вс', 'пн', 'вт', 'ср', 'чт', 'пт', 'сб'];
const MONTHS = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const now = new Date();
const start = new Date(now); start.setHours(0, 0, 0, 0);
if (now.getHours() >= 20) start.setDate(start.getDate() + 1);
const days = Array.from({ length: 7 }, (_, i) => { const d = new Date(start); d.setDate(d.getDate() + i); return d; });
let selDay = 0, selSlot = null;

// Детерминированная «занятость», чтобы расписание выглядело живым и не прыгало
const busy = (d, h) => {
  let x = d.getFullYear() * 400 + d.getMonth() * 32 + d.getDate() * 7 + h * 13;
  x = Math.sin(x) * 10000;
  return x - Math.floor(x) < 0.35;
};
const hoursFor = d => d.getDay() === 0 ? [10, 11, 12, 13, 14, 15, 16, 17] : [8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20];

daysEl.innerHTML = days.map((d, i) => `<button type="button" role="radio" class="day" data-i="${i}" aria-label="${d.getDate()} ${MONTHS[d.getMonth()]}"><small>${i === 0 && d.toDateString() === now.toDateString() ? 'сег' : DOW[d.getDay()]}</small><b>${d.getDate()}</b></button>`).join('');
function renderSlots() {
  const d = days[selDay];
  daysEl.querySelectorAll('.day').forEach((b, i) => { b.classList.toggle('is-active', i === selDay); b.setAttribute('aria-checked', i === selDay); });
  const isToday = d.toDateString() === now.toDateString();
  const hs = hoursFor(d);
  let free = 0;
  slotsEl.innerHTML = hs.map(h => {
    const off = busy(d, h) || (isToday && h <= now.getHours());
    if (!off) free++;
    return `<button type="button" role="radio" class="slot ${selSlot === h ? 'is-active' : ''}" data-h="${h}" ${off ? 'disabled aria-label="' + h + ':00 — занято"' : ''} aria-checked="${selSlot === h}">${h}:00</button>`;
  }).join('');
  document.getElementById('slotsHint').textContent = `· свободно ${free} из ${hs.length}`;
}
daysEl.addEventListener('click', e => {
  const b = e.target.closest('.day'); if (!b) return;
  selDay = +b.dataset.i; selSlot = null; renderSlots();
});
slotsEl.addEventListener('click', e => {
  const b = e.target.closest('.slot'); if (!b || b.disabled) return;
  selSlot = +b.dataset.h; renderSlots();
  document.getElementById('slotError').textContent = '';
});
renderSlots();

// «Записаться с этим расчётом» → список работ в форму
const bWhat = document.getElementById('bWhat');
document.getElementById('mobileCtaBtn').addEventListener('click', () => checks().length && document.getElementById('sumBook').click());
document.getElementById('sumBook').addEventListener('click', () => {
  const sel = checks();
  if (!sel.length) return;
  const cls = carClass.querySelector('.is-active').textContent;
  bWhat.value = `${sel.map(c => c.dataset.name).join(', ')}. Тип авто: ${cls.toLowerCase()}. Расчёт: ${sumPrice.textContent}.`;
  bWhat.classList.remove('is-prefilled'); void bWhat.offsetWidth; bWhat.classList.add('is-prefilled');
});

// Форма
const form = document.getElementById('bookingForm');
const phone = document.getElementById('bPhone');
phone.addEventListener('input', () => {
  let d = phone.value.replace(/\D/g, '');
  if (!d) { phone.value = ''; return; }
  if (d.startsWith('8')) d = '7' + d.slice(1);
  if (!d.startsWith('7')) d = '7' + d;
  d = d.slice(0, 11);
  const p = [d.slice(1, 4), d.slice(4, 7), d.slice(7, 9), d.slice(9, 11)];
  let out = '+7';
  if (p[0]) out += ` (${p[0]}`;
  if (p[0].length === 3) out += ')';
  if (p[1]) out += ` ${p[1]}`;
  if (p[2]) out += `-${p[2]}`;
  if (p[3]) out += `-${p[3]}`;
  phone.value = out;
});
const rules = {
  name: v => v.trim().length >= 2 || 'Введите имя',
  phone: v => v.replace(/\D/g, '').length === 11 || 'Введите номер полностью',
};
function validate(f) {
  const res = rules[f.name](f.value);
  const wrap = f.closest('.form__field');
  wrap.classList.toggle('has-error', res !== true);
  f.setAttribute('aria-invalid', res !== true);
  wrap.querySelector('.form__error').textContent = res === true ? '' : res;
  return res === true;
}
Object.keys(rules).forEach(n => {
  const f = form.elements[n];
  f.addEventListener('blur', () => f.value && validate(f));
  f.addEventListener('input', () => f.closest('.has-error') && validate(f));
});
const agree = document.getElementById('bAgree');
agree.addEventListener('change', () => agree.closest('.form__check').classList.toggle('has-error', !agree.checked));

form.addEventListener('submit', e => {
  e.preventDefault();
  if (selSlot === null) {
    document.getElementById('slotError').textContent = 'Выберите время визита';
    slotsEl.querySelector('.slot:not(:disabled)')?.focus();
    return;
  }
  const bad = Object.keys(rules).find(n => !validate(form.elements[n]));
  agree.closest('.form__check').classList.toggle('has-error', !agree.checked);
  if (bad) { form.elements[bad].focus(); return; }
  if (!agree.checked) { agree.focus(); return; }
  const d = days[selDay];
  const ok = document.getElementById('bSuccess');
  ok.innerHTML = `<strong>Записали вас на ${d.getDate()} ${MONTHS[d.getMonth()]} в ${selSlot}:00.</strong><span>Пришлём напоминание в SMS накануне. Если планы изменятся — просто ответьте на него.</span>`;
  ok.hidden = false;
  const btn = document.getElementById('bSubmit'); btn.disabled = true;
  setTimeout(() => { form.reset(); selSlot = null; renderSlots(); ok.hidden = true; btn.disabled = false; }, 7000);
});

// ——— Мобильная панель ———
const mobileCta = document.getElementById('mobileCta');
new IntersectionObserver(([e]) => mobileCta.classList.toggle('is-hidden', e.isIntersecting), { threshold: 0.1 })
  .observe(document.getElementById('booking'));

// ——— Появление блоков ———
const io = new IntersectionObserver(entries => entries.forEach(e => {
  if (e.isIntersecting) { e.target.classList.add('is-visible'); io.unobserve(e.target); }
}), { threshold: 0.15, rootMargin: '0px 0px -40px 0px' });
[['.section__head', 0], ['.service', 40], ['.process li', 60], ['.inside__item', 60], ['.status__card', 0], ['.booking__when', 0], ['.booking__who', 60], ['.faq__list', 0], ['.map', 0], ['.trust li', 50]]
  .forEach(([sel, step]) => document.querySelectorAll(sel).forEach((el, i) => {
    el.style.setProperty('--d', `${Math.min(i, 5) * step}ms`);
    el.classList.add('reveal'); io.observe(el);
  }));
