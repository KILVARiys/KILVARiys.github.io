const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;
const RATE = 0.149;
const fmt = n => new Intl.NumberFormat('ru-RU').format(Math.round(n));
const rub = n => `${fmt(n)} ₽`;

// ——— Данные каталога ———
const CARS = [
  { id: 'mercedes-e', brand: 'Mercedes-Benz', model: 'E 200', year: 2024, km: 0, price: 8900000, body: 'sedan', engine: '2.0 бензин, 197 л.с.', gearbox: 'Автомат 9G', drive: 'Задний', color: 'Белый', features: ['Матричные фары Digital Light', 'Панорамная крыша', 'Камеры 360°', 'Подогрев и вентиляция сидений'] },
  { id: 'bmw-x5', brand: 'BMW', model: 'X5 xDrive40d', year: 2021, km: 68000, price: 7450000, body: 'crossover', engine: '3.0 дизель, 340 л.с.', gearbox: 'Автомат 8 ст.', drive: 'Полный', color: 'Серебристый', features: ['Пакет M Sport', 'Пневмоподвеска', 'Проекция на лобовое стекло', 'Аудио Harman Kardon'] },
  { id: 'lexus-rx', brand: 'Lexus', model: 'RX 350', year: 2023, km: 21000, price: 8200000, body: 'crossover', engine: '2.4 бензин, 279 л.с.', gearbox: 'Автомат 8 ст.', drive: 'Полный', color: 'Белый перламутр', features: ['Аудио Mark Levinson', 'Адаптивный круиз-контроль', 'Электропривод багажника', 'Вентиляция сидений'] },
  { id: 'audi-a6', brand: 'Audi', model: 'A6 allroad quattro', year: 2022, km: 54000, price: 5900000, body: 'wagon', engine: '3.0 дизель, 249 л.с.', gearbox: 'Автомат 8 ст.', drive: 'Полный', color: 'Белый', features: ['Пневмоподвеска', 'Virtual Cockpit', 'Матричные фары', 'Фаркоп'] },
  { id: 'camry', brand: 'Toyota', model: 'Camry 2.5', year: 2021, km: 61000, price: 3150000, body: 'sedan', engine: '2.5 бензин, 200 л.с.', gearbox: 'Автомат 8 ст.', drive: 'Передний', color: 'Серый металлик', features: ['Кожаный салон', 'Камера заднего вида', 'Подогрев руля', 'Один владелец'] },
  { id: 'tiguan', brand: 'Volkswagen', model: 'Tiguan R-Line', year: 2021, km: 47000, price: 3390000, body: 'crossover', engine: '2.0 бензин, 220 л.с.', gearbox: 'Робот DSG 7', drive: 'Полный', color: 'Тёмно-серый', features: ['Пакет R-Line', 'Цифровая приборная панель', 'Бесключевой доступ', 'Обслуживался у дилера'] },
  { id: 'sportage', brand: 'Kia', model: 'Sportage', year: 2023, km: 18000, price: 3290000, body: 'crossover', engine: '2.0 бензин, 150 л.с.', gearbox: 'Автомат 6 ст.', drive: 'Полный', color: 'Чёрный', features: ['Изогнутый экран 12,3"', 'Подогрев всех сидений', 'Камера заднего вида', 'Гарантия завода до 2028'] },
  { id: 'tucson', brand: 'Hyundai', model: 'Tucson', year: 2022, km: 35000, price: 2990000, body: 'crossover', engine: '2.0 бензин, 150 л.с.', gearbox: 'Автомат 6 ст.', drive: 'Полный', color: 'Белый', features: ['Скрытые фары', 'Беспроводная зарядка', 'Климат-контроль 2 зоны', 'Один владелец'] },
  { id: 'monjaro', brand: 'Geely', model: 'Monjaro', year: 2025, km: 0, price: 4199000, body: 'crossover', engine: '2.0 турбо, 238 л.с.', gearbox: 'Автомат 8 ст.', drive: 'Полный', color: 'Серебристый', features: ['Проекция на лобовое стекло', 'Аудио Bose', 'Массаж передних сидений', 'Камеры 360°'] },
  { id: 'jolion', brand: 'Haval', model: 'Jolion', year: 2025, km: 0, price: 2249000, body: 'crossover', engine: '1.5 турбо, 143 л.с.', gearbox: 'Робот 7 ст.', drive: 'Передний', color: 'Белый', features: ['Экран 10,25"', 'Камера заднего вида', 'Подогрев сидений и руля', 'Гарантия 5 лет'] },
];
const BODY = { sedan: 'Седан', crossover: 'Кроссовер', wagon: 'Универсал' };
const carName = c => `${c.brand} ${c.model}`;
const isNew = c => c.km === 0;

function monthly(price, downPct = 20, months = 84) {
  const loan = price * (1 - downPct / 100);
  if (loan <= 0) return 0;
  const r = RATE / 12;
  return loan * r / (1 - Math.pow(1 + r, -months));
}

// ——— Шапка и меню ———
const header = document.getElementById('header');
const onScroll = () => header.classList.toggle('is-scrolled', window.scrollY > 20);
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

// ——— Каталог ———
const brands = [...new Set(CARS.map(c => c.brand))].sort();
for (const id of ['qsBrand', 'fBrand']) {
  const sel = document.getElementById(id);
  brands.forEach(b => sel.add(new Option(b, b)));
}

const state = { cond: '', body: '', brand: '', price: '', sort: 'price-asc' };
let favs = new Set();
try { favs = new Set(JSON.parse(localStorage.getItem('nord-favs') || '[]')); } catch {}

function filtered(s = state) {
  const list = CARS.filter(c =>
    (!s.cond || (s.cond === 'new') === isNew(c)) &&
    (!s.body || c.body === s.body) &&
    (!s.brand || c.brand === s.brand) &&
    (!s.price || c.price <= +s.price));
  const [key, dir] = s.sort.split('-');
  const val = { price: c => c.price, year: c => c.year, km: c => c.km }[key];
  return list.sort((a, b) => dir === 'asc' ? val(a) - val(b) : val(b) - val(a));
}

const plural = (n, one, few, many) => {
  const m10 = n % 10, m100 = n % 100;
  return m10 === 1 && m100 !== 11 ? one : m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20) ? few : many;
};

const carsEl = document.getElementById('cars');
const heart = '<svg viewBox="0 0 24 24"><path d="M12 20s-7-4.4-9.2-8.6C1.3 8.4 3 5 6.4 5c2 0 3.3 1.1 4 2.3h3.2C14.3 6.1 15.6 5 17.6 5 21 5 22.7 8.4 21.2 11.4 19 15.6 12 20 12 20z"/></svg>';

function render() {
  const list = filtered();
  document.getElementById('count').textContent = `${list.length} ${plural(list.length, 'автомобиль', 'автомобиля', 'автомобилей')} в наличии`;
  document.getElementById('empty').hidden = list.length > 0;
  carsEl.innerHTML = list.map((c, i) => `
    <article class="car is-entering" style="--d:${Math.min(i, 5) * 40}ms" data-id="${c.id}">
      <div class="car__media" data-open>
        <img src="img/cars/${c.id}.jpg" alt="${carName(c)}" loading="lazy">
        <span class="badge ${isNew(c) ? 'badge--new' : ''}">${isNew(c) ? 'Новый' : 'С пробегом'}</span>
        <button class="fav" aria-label="В избранное" aria-pressed="${favs.has(c.id)}" data-fav>${heart}</button>
      </div>
      <div class="car__body">
        <h3 class="car__title">${carName(c)}</h3>
        <div class="car__meta">
          <span>${c.year}</span>
          <span>${isNew(c) ? 'Без пробега' : fmt(c.km) + ' км'}</span>
          <span>${c.engine.split(',')[0]}</span>
          <span>${c.drive}</span>
        </div>
        <div class="car__foot">
          <p class="car__price">${rub(c.price)}<span class="car__monthly">от ${rub(monthly(c.price))}/мес</span></p>
          <button class="btn btn--ghost car__more" data-open>Подробнее</button>
        </div>
      </div>
    </article>`).join('');
}

// Фильтры
function setGroup(container, btn, attr) {
  container.querySelectorAll('button').forEach(b => {
    const on = b === btn;
    b.classList.toggle('is-active', on);
    if (b.hasAttribute('aria-checked')) b.setAttribute('aria-checked', on);
  });
}
const segCond = document.querySelector('#filters .segmented');
segCond.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  setGroup(segCond, b); state.cond = b.dataset.cond; render();
});
const chips = document.querySelector('#filters .chips');
chips.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  setGroup(chips, b); state.body = b.dataset.body; render();
});
const fBrand = document.getElementById('fBrand'), fPrice = document.getElementById('fPrice'), fSort = document.getElementById('fSort');
fBrand.addEventListener('change', () => { state.brand = fBrand.value; render(); });
fPrice.addEventListener('change', () => { state.price = fPrice.value; render(); });
fSort.addEventListener('change', () => { state.sort = fSort.value; render(); });

function applyFilters(next) {
  Object.assign(state, next);
  fBrand.value = state.brand; fPrice.value = state.price;
  setGroup(segCond, segCond.querySelector(`[data-cond="${state.cond}"]`));
  setGroup(chips, chips.querySelector(`[data-body="${state.body}"]`));
  render();
}
document.getElementById('resetFilters').addEventListener('click', () => applyFilters({ cond: '', body: '', brand: '', price: '' }));

// Избранное и открытие карточки
carsEl.addEventListener('click', e => {
  const card = e.target.closest('.car'); if (!card) return;
  const favBtn = e.target.closest('[data-fav]');
  if (favBtn) {
    const id = card.dataset.id;
    favs.has(id) ? favs.delete(id) : favs.add(id);
    favBtn.setAttribute('aria-pressed', favs.has(id));
    favBtn.setAttribute('aria-label', favs.has(id) ? 'Убрать из избранного' : 'В избранное');
    try { localStorage.setItem('nord-favs', JSON.stringify([...favs])); } catch {}
    return;
  }
  if (e.target.closest('[data-open]')) openCar(card.dataset.id);
});

// ——— Быстрый поиск на первом экране ———
const qs = { brand: document.getElementById('qsBrand'), body: document.getElementById('qsBody'), price: document.getElementById('qsPrice') };
const qsSubmit = document.getElementById('qsSubmit');
function qsState() { return { ...state, cond: '', brand: qs.brand.value, body: qs.body.value, price: qs.price.value }; }
function updateQs() {
  const n = filtered(qsState()).length;
  qsSubmit.textContent = n ? `Показать ${n} ${plural(n, 'авто', 'авто', 'авто')}` : 'Нет совпадений';
  qsSubmit.disabled = n === 0;
}
Object.values(qs).forEach(s => s.addEventListener('change', updateQs));
document.getElementById('quickSearch').addEventListener('submit', e => {
  e.preventDefault();
  applyFilters({ cond: '', brand: qs.brand.value, body: qs.body.value, price: qs.price.value });
  document.getElementById('catalog').scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth' });
});

// ——— Модалка автомобиля ———
const modal = document.getElementById('carModal');
let modalCar = null;
function openCar(id) {
  const c = CARS.find(x => x.id === id); modalCar = c;
  document.getElementById('mImg').src = `img/cars/${c.id}.jpg`;
  document.getElementById('mImg').alt = carName(c);
  const badge = document.getElementById('mBadge');
  badge.textContent = isNew(c) ? 'Новый' : 'С пробегом';
  badge.className = 'badge ' + (isNew(c) ? 'badge--new' : '');
  document.getElementById('mTitle').textContent = `${carName(c)}, ${c.year}`;
  document.getElementById('mPrice').textContent = rub(c.price);
  document.getElementById('mMonthly').textContent = `или от ${rub(monthly(c.price))} в месяц в кредит`;
  const specs = [['Пробег', isNew(c) ? 'Без пробега' : fmt(c.km) + ' км'], ['Двигатель', c.engine], ['Коробка', c.gearbox], ['Привод', c.drive], ['Кузов', BODY[c.body]], ['Цвет', c.color]];
  document.getElementById('mSpecs').innerHTML = specs.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join('');
  document.getElementById('mFeatures').innerHTML = c.features.map(f => `<li>${f}</li>`).join('');
  modal.showModal();
  modal.scrollTop = 0;
}
document.getElementById('mClose').addEventListener('click', () => modal.close());
modal.addEventListener('click', e => { if (e.target === modal) modal.close(); });
document.getElementById('mTest').addEventListener('click', () => { modal.close(); prefillRequest('Тест-драйв', modalCar.id); });
document.getElementById('mCredit').addEventListener('click', () => { modal.close(); cCar.value = modalCar.id; calc(); });

// ——— Кредитный калькулятор ———
const cCar = document.getElementById('cCar');
const cDown = document.getElementById('cDown');
const cTerm = document.getElementById('cTerm');
let term = 84;
CARS.slice().sort((a, b) => a.price - b.price).forEach(c => cCar.add(new Option(`${carName(c)} — ${rub(c.price)}`, c.id)));
cCar.value = 'tiguan';

function calc() {
  const c = CARS.find(x => x.id === cCar.value);
  const pct = +cDown.value;
  const down = c.price * pct / 100;
  const loan = c.price - down;
  const pay = monthly(c.price, pct, term);
  cDown.style.setProperty('--fill', `${pct / 70 * 100}%`);
  document.getElementById('cDownOut').textContent = `${pct}% · ${rub(down)}`;
  document.getElementById('cPayment').textContent = rub(pay);
  document.getElementById('cLoan').textContent = rub(loan);
  document.getElementById('cOver').textContent = rub(Math.max(0, pay * term - loan));
}
cCar.addEventListener('change', calc);
cDown.addEventListener('input', calc);
cTerm.addEventListener('click', e => {
  const b = e.target.closest('button'); if (!b) return;
  setGroup(cTerm, b); term = +b.dataset.term; calc();
});
calc();
document.getElementById('cApply').addEventListener('click', () => prefillRequest('Кредит', cCar.value));

// ——— Заявка ———
const rType = document.getElementById('rType');
const rCar = document.getElementById('rCar');
const rDate = document.getElementById('rDate');
const form = document.getElementById('requestForm');
const phone = document.getElementById('rPhone');
CARS.forEach(c => rCar.add(new Option(`${carName(c)}, ${c.year}`, c.id)));
const toISO = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
rDate.min = toISO(new Date());
rDate.max = toISO(new Date(Date.now() + 45 * 864e5));

function setType(value) {
  const b = rType.querySelector(`[data-value="${value}"]`) || rType.querySelector('button');
  setGroup(rType, b);
  document.getElementById('rTradeField').hidden = b.dataset.value !== 'Trade-in';
  document.getElementById('rDateField').hidden = !['Тест-драйв', 'Trade-in'].includes(b.dataset.value);
  document.getElementById('rSubmit').textContent = {
    'Тест-драйв': 'Записаться на тест-драйв', 'Кредит': 'Отправить заявку на кредит',
    'Trade-in': 'Оценить мой автомобиль', 'Консультация': 'Получить консультацию' }[b.dataset.value];
}
rType.addEventListener('click', e => { const b = e.target.closest('button'); if (b) setType(b.dataset.value); });
setType('Тест-драйв');

function flash(el) { el.classList.remove('is-prefilled'); void el.offsetWidth; el.classList.add('is-prefilled'); }
function prefillRequest(type, carId) {
  setType(type);
  if (carId) { rCar.value = carId; flash(rCar); }
}
// Любая ссылка с data-type ведёт к форме и выбирает тип заявки
document.querySelectorAll('a[data-type]').forEach(a => a.addEventListener('click', () => {
  if (a.id !== 'cApply' && a.id !== 'mTest') prefillRequest(a.dataset.type);
}));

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
const agree = document.getElementById('rAgree');
agree.addEventListener('change', () => agree.closest('.form__check').classList.toggle('has-error', !agree.checked));

form.addEventListener('submit', e => {
  e.preventDefault();
  const bad = Object.keys(rules).find(n => !validate(form.elements[n]));
  agree.closest('.form__check').classList.toggle('has-error', !agree.checked);
  if (bad) { form.elements[bad].focus(); return; }
  if (!agree.checked) { agree.focus(); return; }
  // Здесь — отправка в CRM / Telegram
  const btn = document.getElementById('rSubmit'), ok = document.getElementById('rSuccess');
  ok.hidden = false; btn.disabled = true;
  setTimeout(() => { form.reset(); setType('Тест-драйв'); ok.hidden = true; btn.disabled = false; }, 6000);
});

// ——— Мобильная панель ———
const mobileCta = document.getElementById('mobileCta');
new IntersectionObserver(([e]) => mobileCta.classList.toggle('is-hidden', e.isIntersecting), { threshold: 0.15 })
  .observe(document.getElementById('request'));

// ——— Появление блоков ———
const io = new IntersectionObserver(entries => entries.forEach(e => {
  if (e.isIntersecting) { e.target.classList.add('is-visible'); io.unobserve(e.target); }
}), { threshold: 0.15, rootMargin: '0px 0px -40px 0px' });
[['.section__head', 0], ['.step', 70], ['.why__item', 60], ['.review', 60], ['.calc', 0], ['.form', 0], ['.map', 0], ['.credit__info', 0], ['.request__info', 0]]
  .forEach(([sel, step]) => document.querySelectorAll(sel).forEach((el, i) => {
    el.style.setProperty('--d', `${Math.min(i, 4) * step}ms`);
    el.classList.add('reveal'); io.observe(el);
  }));

render();
updateQs();
