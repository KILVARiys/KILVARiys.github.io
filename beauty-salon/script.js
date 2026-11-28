const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

// Шапка: фон при прокрутке
const header = document.getElementById('header');
const onScroll = () => header.classList.toggle('is-scrolled', window.scrollY > 20);
window.addEventListener('scroll', onScroll, { passive: true });
onScroll();

// Мобильное меню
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
document.addEventListener('click', e => {
  if (nav.classList.contains('is-open') && !header.contains(e.target)) setMenu(false);
});

// Подсветка текущего раздела в меню
const navLinks = [...nav.querySelectorAll('a')];
const spy = new IntersectionObserver(entries => {
  entries.forEach(e => {
    if (!e.isIntersecting) return;
    navLinks.forEach(a => a.classList.toggle('is-current', a.getAttribute('href') === '#' + e.target.id));
  });
}, { rootMargin: '-45% 0px -50% 0px' });
document.querySelectorAll('.hero, section[id]').forEach(s => spy.observe(s));

// Табы услуг
const tabs = [...document.querySelectorAll('.tab')];
function selectTab(tab) {
  tabs.forEach(t => {
    const on = t === tab;
    t.classList.toggle('is-active', on);
    t.setAttribute('aria-selected', on);
  });
  document.querySelectorAll('.price').forEach(p => p.classList.toggle('is-active', p.dataset.panel === tab.dataset.tab));
}
tabs.forEach(tab => tab.addEventListener('click', () => selectTab(tab)));
// Стрелки влево/вправо между табами
document.querySelector('.tabs').addEventListener('keydown', e => {
  const i = tabs.indexOf(document.activeElement);
  if (i < 0 || !['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
  const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
  next.focus(); selectTab(next);
});

// Форма записи
const form = document.getElementById('bookingForm');
const phone = document.getElementById('phone');
const date = document.getElementById('date');
const time = document.getElementById('time');
const service = document.getElementById('service');
const master = document.getElementById('master');

// Подставить значение в select формы и проскроллить к ней
function prefill(select, value) {
  const opt = [...select.options].find(o => o.value === value || o.text === value);
  if (!opt) return;
  select.value = opt.value;
  select.closest('.form__field').classList.remove('has-error');
  select.closest('.form__field').querySelector('.form__error') && (select.closest('.form__field').querySelector('.form__error').textContent = '');
  select.classList.remove('is-prefilled');
  void select.offsetWidth;
  select.classList.add('is-prefilled');
}

// Услуги: строка раскрывает описание процедуры (открыта одна за раз)
document.querySelectorAll('.service').forEach(card => {
  const row = card.querySelector('.price__row');
  row.addEventListener('click', () => {
    const open = !card.classList.contains('is-open');
    card.closest('.price').querySelectorAll('.service.is-open').forEach(c => {
      c.classList.remove('is-open');
      c.querySelector('.price__row').setAttribute('aria-expanded', false);
    });
    card.classList.toggle('is-open', open);
    row.setAttribute('aria-expanded', open);
  });
});

// «Записаться на услугу» → категория в форме
const panelService = { hair: 'Стрижка / укладка', nails: 'Маникюр / педикюр', face: 'Уход за лицом', brows: 'Брови и ресницы' };
document.querySelectorAll('.service__book').forEach(btn => btn.addEventListener('click', () => {
  const panel = btn.closest('.price').dataset.panel;
  const value = /крашив|AirTouch|балаяж/i.test(btn.dataset.title) ? 'Окрашивание' : panelService[panel];
  prefill(service, value);
  document.getElementById('booking').scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth' });
  setTimeout(() => document.getElementById('name').focus({ preventScroll: true }), reduceMotion ? 0 : 600);
}));

// «Записаться к мастеру» → мастер в форме
document.querySelectorAll('.master__book').forEach(a => a.addEventListener('click', () => prefill(master, a.dataset.master)));

// Дата: от сегодня до +60 дней
const toISO = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const today = new Date();
date.min = toISO(today);
date.max = toISO(new Date(today.getTime() + 60 * 864e5));

// Слоты 9:00–20:00; на сегодня — только будущие
function fillTimes() {
  const prev = time.value;
  const isToday = date.value === toISO(new Date());
  const nowH = new Date().getHours();
  time.innerHTML = '<option value="">—</option>';
  for (let h = 9; h <= 20; h++) {
    if (isToday && h <= nowH) continue;
    time.add(new Option(`${h}:00`, `${h}:00`));
  }
  if ([...time.options].some(o => o.value === prev)) time.value = prev;
  if (date.value && time.options.length === 1) time.options[0].text = 'Нет свободного времени';
}
date.addEventListener('change', fillTimes);
fillTimes();

// Маска телефона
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
  service: v => !!v || 'Выберите услугу',
  date: v => !!v || 'Выберите дату',
  time: v => !!v || 'Выберите время',
};

function validate(field) {
  const res = rules[field.name](field.value);
  const wrap = field.closest('.form__field');
  wrap.classList.toggle('has-error', res !== true);
  field.setAttribute('aria-invalid', res !== true);
  wrap.querySelector('.form__error').textContent = res === true ? '' : res;
  return res === true;
}

Object.keys(rules).forEach(n => {
  const f = form.elements[n];
  f.addEventListener('blur', () => f.value && validate(f));
  f.addEventListener('input', () => f.closest('.has-error') && validate(f));
  f.addEventListener('change', () => f.closest('.has-error') && validate(f));
});
const agree = document.getElementById('agree');
agree.addEventListener('change', () => agree.closest('.form__check').classList.toggle('has-error', !agree.checked));

form.addEventListener('submit', e => {
  e.preventDefault();
  const results = Object.keys(rules).map(n => [n, validate(form.elements[n])]);
  agree.closest('.form__check').classList.toggle('has-error', !agree.checked);
  const firstBad = results.find(([, ok]) => !ok);
  if (firstBad) { form.elements[firstBad[0]].focus(); return; }
  if (!agree.checked) { agree.focus(); return; }

  // Здесь можно отправить данные на сервер / в Telegram-бота
  const btn = form.querySelector('button[type="submit"]');
  const success = document.getElementById('formSuccess');
  success.hidden = false;
  btn.disabled = true;
  setTimeout(() => {
    form.reset();
    fillTimes();
    btn.disabled = false;
    success.hidden = true;
  }, 6000);
});

// Слайдер отзывов: стрелки, точки, свайп, автопрокрутка с паузой
const slider = document.querySelector('.slider');
const track = document.getElementById('sliderTrack');
const slides = track.children.length;
const dots = document.getElementById('dots');
let current = 0;
let timer;

for (let i = 0; i < slides; i++) {
  const d = document.createElement('button');
  d.setAttribute('aria-label', `Отзыв ${i + 1}`);
  d.addEventListener('click', () => go(i));
  dots.appendChild(d);
}

function go(i) {
  current = (i + slides) % slides;
  track.style.transform = `translateX(-${current * 100}%)`;
  [...dots.children].forEach((d, k) => {
    d.classList.toggle('is-active', k === current);
    d.setAttribute('aria-current', k === current);
  });
  restart();
}
function restart() {
  clearInterval(timer);
  if (!reduceMotion) timer = setInterval(() => go(current + 1), 7000);
}
document.getElementById('prev').addEventListener('click', () => go(current - 1));
document.getElementById('next').addEventListener('click', () => go(current + 1));
// Пауза, пока пользователь читает или вкладка скрыта
slider.addEventListener('pointerenter', () => clearInterval(timer));
slider.addEventListener('pointerleave', restart);
slider.addEventListener('focusin', () => clearInterval(timer));
document.addEventListener('visibilitychange', () => document.hidden ? clearInterval(timer) : restart());

// Свайп: трек идёт за пальцем 1:1, быстрый флик листает даже на короткой дистанции
let startX = 0, startT = 0, dx = 0, dragging = false;
track.addEventListener('pointerdown', e => {
  if (e.pointerType === 'mouse') return;
  dragging = true; startX = e.clientX; startT = performance.now(); dx = 0;
  track.classList.add('is-dragging');
  clearInterval(timer);
});
track.addEventListener('pointermove', e => {
  if (!dragging) return;
  dx = e.clientX - startX;
  const atEdge = (current === 0 && dx > 0) || (current === slides - 1 && dx < 0);
  const offset = atEdge ? dx * 0.3 : dx; // сопротивление на краях
  track.style.transform = `translateX(calc(-${current * 100}% + ${offset}px))`;
});
const endDrag = () => {
  if (!dragging) return;
  dragging = false;
  track.classList.remove('is-dragging');
  const velocity = Math.abs(dx) / (performance.now() - startT);
  const w = slider.clientWidth;
  if ((Math.abs(dx) > w * 0.2 || velocity > 0.11) && Math.abs(dx) > 10) {
    const next = current + (dx < 0 ? 1 : -1);
    go(Math.max(0, Math.min(slides - 1, next)));
  } else go(current);
};
track.addEventListener('pointerup', endDrag);
track.addEventListener('pointercancel', endDrag);
go(0);

// Лайтбокс для работ
const lightbox = document.getElementById('lightbox');
const lbImg = document.getElementById('lightboxImg');
const lbCap = document.getElementById('lightboxCaption');
document.querySelectorAll('.gallery__item').forEach(item => {
  item.tabIndex = 0;
  item.setAttribute('role', 'button');
  const open = () => {
    const img = item.querySelector('img');
    lbImg.src = img.src; lbImg.alt = img.alt;
    lbCap.textContent = item.querySelector('figcaption').textContent;
    lightbox.showModal();
  };
  item.addEventListener('click', open);
  item.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } });
});
document.getElementById('lightboxClose').addEventListener('click', () => lightbox.close());
lightbox.addEventListener('click', e => { if (e.target === lightbox) lightbox.close(); });

// Мобильная панель записи прячется, когда форма уже на экране
const mobileCta = document.getElementById('mobileCta');
new IntersectionObserver(([e]) => mobileCta.classList.toggle('is-hidden', e.isIntersecting), { threshold: 0.15 })
  .observe(document.getElementById('booking'));

// Появление блоков: один вход на контейнер, в сетках — короткий каскад
const io = new IntersectionObserver(entries => {
  entries.forEach(e => {
    if (e.isIntersecting) { e.target.classList.add('is-visible'); io.unobserve(e.target); }
  });
}, { threshold: 0.15, rootMargin: '0px 0px -40px 0px' });
const groups = [
  ['.section__head', 0],
  ['.feature', 60],
  ['.master', 70],
  ['.gallery__item', 50],
  ['.form', 0],
  ['.contacts__info', 0],
  ['.map', 0],
];
groups.forEach(([sel, step]) => {
  document.querySelectorAll(sel).forEach((el, i) => {
    el.style.setProperty('--d', `${Math.min(i, 4) * step}ms`);
    el.classList.add('reveal');
    io.observe(el);
  });
});
