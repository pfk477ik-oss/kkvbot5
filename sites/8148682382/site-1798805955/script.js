
const contentTypeEl = document.getElementById('contentType');
const topicEl = document.getElementById('topic');
const toneEl = document.getElementById('tone');
const lengthEl = document.getElementById('length');
const generateBtn = document.getElementById('generateBtn');
const btnText = generateBtn.querySelector('.btn-text');
const loader = generateBtn.querySelector('.loader');
const outputArea = document.getElementById('outputArea');
const copyBtn = document.getElementById('copyBtn');
const downloadBtn = document.getElementById('downloadBtn');
const wordCountEl = document.getElementById('wordCount');
const charCountEl = document.getElementById('charCount');
const historyListEl = document.getElementById('historyList');
const clearHistoryBtn = document.getElementById('clearHistoryBtn');
const themeToggle = document.getElementById('themeToggle');
const toast = document.getElementById('toast');

const HISTORY_KEY = 'mobde_ai_history';

// Theme Toggle
const savedTheme = localStorage.getItem('mobde_theme') || 'light';
document.documentElement.setAttribute('data-theme', savedTheme);
themeToggle.textContent = savedTheme === 'dark' ? '☀️' : '🌙';

themeToggle.addEventListener('click', () => {
  const current = document.documentElement.getAttribute('data-theme');
  const next = current === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  localStorage.setItem('mobde_theme', next);
  themeToggle.textContent = next === 'dark' ? '☀️' : '🌙';
});

// Smart Client-Side Generator (works offline without API key)
function buildGeneratedContent(type, topic, tone, length) {
  const toneIntro = {
    professional: 'في إطار التطوير المستمر وتقديم أفضل الحلول،',
    friendly: 'أهلاً بكم يا أصدقاء! حابين نشارككم اليوم فكرة رائعة حول',
    creative: 'تخيل معي عالماً يتغيّر فيه كل شيء للأفضل من خلال',
    persuasive: 'هل تبحث عن نقلة نوعية حقيقية؟ إليك السر حول'
  }[tone];

  const toneCTA = {
    professional: 'تواصل معنا اليوم للاطلاع على كافة التفاصيل والاستفادة من هذه التجربة.',
    friendly: 'شاركونا رأيكم في التعليقات، ومتحمسين نسمع تجاربكم!',
    creative: 'الخطوة الأولى نحو الإبداع تبدأ بقرارك الآن. انطلق!',
    persuasive: 'لا تفوّت الفرصة! ابدأ الآن واستفد من المزايا الحصرية قبل انتهاء الوقت.'
  }[tone];

  const templates = {
    social: `${toneIntro} ${topic}.

✨ أبرز النقاط:
- قيمة حقيقية تلبي احتياجك اليومي بسهولة.
- تصميم ذكي ونتائج ملموسة في وقت قياسي.
- تجربة مرنة تناسب الجميع.

${toneCTA}

#صناعة_المحتوى #ذكاء_اصطناعي #إبداع #تطوير`,

    article: `عنوان المقال: كل ما تحتاج معرفته حول ${topic}

مقدمة:
${toneIntro} أصبح الحديث عن "${topic}" من أهم الموضوعات التي تشغل بال الكثيرين في وقتنا الحاضر، نظراً لتأثيره المباشر على الكفاءة وجودة النتائج.

المحور الرئيسي:
عند التركيز على "${topic}"، نلاحظ أن التخطيط السليم والاستفادة من الأدوات الحديثة يختصر الكثير من الوقت والجهد، ويفتح آفاقاً جديدة للابتكار والنمو المستدام.

خاتمة:
في النهاية، يظل الاستثمار في الفهم العميق والتطبيق العملي هو المفتاح الحقيقي للنجاح. ${toneCTA}`,

    email: `الموضوع: فرصة مميزة تتعلق بـ ${topic}

مرحباً،

${toneIntro} يسعدنا أن نشاركك تفاصيل حول "${topic}".

نحن نؤمن بأنك تستحق الأفضل، ولهذا صممنا هذا الحل ليمنحك:
1. سهولة تامة في الاستخدام.
2. نتائج واضحة وسريعة.
3. دعم متواصل لتحقيق أهدافك.

${toneCTA}

مع خالص التحية،
فريق العمل`,

    video: `🎬 فكرة وسيناريو فيديو قصير (Reels / TikTok): ${topic}

[المشهد 1 - الخطاف (0-3 ثوانٍ)]:
لقطة قريبة وسريعة مع جملة: "${toneIntro} ${topic}!"

[المشهد 2 - المحتوى (4-20 ثانية)]:
اعرض 3 فوائد أو نصائح عملية حول "${topic}" باستخدام نصوص واضحة على الشاشة وانتقالات سريعة.

[المشهد 3 - الخاتمة والدعوة للإجراء (21-30 ثانية)]:
${toneCTA}`,

    ad: `🔥 إعلان مميز: ${topic}

${toneIntro} حان الوقت لاكتشاف "${topic}" بالطريقة التي تستحقها!

✅ جودة عالية ونتائج مضمونة.
✅ يوفر وقتك وجهدك من اليوم الأول.
✅ مناسب للجميع وسهل البدء.

👉 ${toneCTA}`
  };

  let result = templates[type] || templates.social;

  if (length === 'long') {
    result += `

📌 نصائح إضافية لتعزيز التأثير:
- احرص على تخصيص الرسالة بما يتناسب مع اهتمامات جمهورك المباشرة.
- استخدم صوراً أو تصاميم بصرية عالية الجودة لدعم النص.
- تابع تفاعل الجمهور وعدّل أسلوبك بناءً على الملاحظات المستمرة.`;
  } else if (length === 'short') {
    result = result.split('

').slice(0, 2).join('

') + `

${toneCTA}`;
  }

  return result;
}

function updateStats(text) {
  const words = text.trim() ? text.trim().split(/\s+/).length : 0;
  wordCountEl.textContent = `الكلمات: ${words}`;
  charCountEl.textContent = `الأحرف: ${text.length}`;
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.remove('hidden');
  setTimeout(() => toast.classList.add('hidden'), 2200);
}

function getTypeLabel(val) {
  const map = {
    social: 'منشور سوشيال ميديا',
    article: 'مقالة قصيرة',
    email: 'إيميل تسويقي',
    video: 'سيناريو فيديو',
    ad: 'إعلان ترويجي'
  };
  return map[val] || val;
}

function renderHistory() {
  const items = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
  if (!items.length) {
    historyListEl.innerHTML = '<p class="muted">لا يوجد سجل محفوظ بعد.</p>';
    return;
  }
  historyListEl.innerHTML = items.map(item => `
    <div class="history-item">
      <div class="history-meta">
        <strong>${getTypeLabel(item.type)}</strong>
        <span>${item.date}</span>
      </div>
      <div class="history-text">${item.text.replace(/</g, '&lt;')}</div>
    </div>
  `).join('');
}

function saveToHistory(type, text) {
  const items = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
  items.unshift({
    type,
    text,
    date: new Date().toLocaleString('ar-EG')
  });
  localStorage.setItem(HISTORY_KEY, JSON.stringify(items.slice(0, 15)));
  renderHistory();
}

generateBtn.addEventListener('click', () => {
  const topic = topicEl.value.trim();
  if (!topic) {
    showToast('الرجاء كتابة موضوع أو فكرة المحتوى أولاً');
    topicEl.focus();
    return;
  }

  generateBtn.disabled = true;
  btnText.textContent = 'جاري التوليد...';
  loader.classList.remove('hidden');

  setTimeout(() => {
    const result = buildGeneratedContent(
      contentTypeEl.value,
      topic,
      toneEl.value,
      lengthEl.value
    );
    outputArea.classList.remove('empty');
    outputArea.textContent = result;
    updateStats(result);
    copyBtn.disabled = false;
    downloadBtn.disabled = false;
    saveToHistory(contentTypeEl.value, result);

    generateBtn.disabled = false;
    btnText.textContent = 'توليد المحتوى الآن';
    loader.classList.add('hidden');
  }, 650);
});

copyBtn.addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(outputArea.textContent);
    showToast('تم نسخ المحتوى بنجاح!');
  } catch {
    showToast('تعذر النسخ تلقائياً');
  }
});

downloadBtn.addEventListener('click', () => {
  const blob = new Blob([outputArea.textContent], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'ai-content.txt';
  a.click();
  URL.revokeObjectURL(url);
});

clearHistoryBtn.addEventListener('click', () => {
  localStorage.removeItem(HISTORY_KEY);
  renderHistory();
  showToast('تم مسح السجل');
});

renderHistory();
