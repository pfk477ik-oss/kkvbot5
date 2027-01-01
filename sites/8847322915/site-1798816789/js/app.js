const storiesGrid = document.getElementById('storiesGrid');
const searchInput = document.getElementById('searchInput');
const categoryBtns = document.querySelectorAll('.cat-btn');
const themeToggle = document.getElementById('themeToggle');

// Modal elements
const storyModal = document.getElementById('storyModal');
const closeModal = document.getElementById('closeModal');
const modalCategory = document.getElementById('modalCategory');
const modalTitle = document.getElementById('modalTitle');
const modalAuthor = document.getElementById('modalAuthor');
const modalReadTime = document.getElementById('modalReadTime');
const modalContent = document.getElementById('modalContent');
const fontIncrease = document.getElementById('fontIncrease');
const fontDecrease = document.getElementById('fontDecrease');

let currentCategory = 'الكل';
let currentFontSize = 1.15;

// Render stories
function renderStories() {
    const query = searchInput.value.trim().toLowerCase();
    const filtered = stories.filter(story => {
        const matchesCategory = currentCategory === 'الكل' || story.category === currentCategory;
        const matchesSearch = story.title.toLowerCase().includes(query) ||
                              story.author.toLowerCase().includes(query) ||
                              story.excerpt.toLowerCase().includes(query);
        return matchesCategory && matchesSearch;
    });

    if (filtered.length === 0) {
        storiesGrid.innerHTML = `<div class="empty-state">لا توجد قصص مطابقة لبحثك حالياً.</div>`;
        return;
    }

    storiesGrid.innerHTML = filtered.map(story => `
        <article class="story-card" onclick="openStory(${story.id})">
            <div>
                <span class="story-badge">${story.category}</span>
                <h3>${story.title}</h3>
                <p>${story.excerpt}</p>
            </div>
            <div class="story-footer">
                <span>بقلم: ${story.author}</span>
                <span class="read-link">اقرأ القصة ←</span>
            </div>
        </article>
    `).join('');
}

// Open story modal
function openStory(id) {
    const story = stories.find(s => s.id === id);
    if (!story) return;

    modalCategory.textContent = story.category;
    modalTitle.textContent = story.title;
    modalAuthor.textContent = `بقلم: ${story.author}`;
    modalReadTime.textContent = story.readTime;
    modalContent.textContent = story.content;
    modalContent.style.fontSize = `${currentFontSize}rem`;

    storyModal.classList.add('show');
    document.body.style.overflow = 'hidden';
}

// Close modal
function hideModal() {
    storyModal.classList.remove('show');
    document.body.style.overflow = '';
}

closeModal.addEventListener('click', hideModal);
storyModal.addEventListener('click', (e) => {
    if (e.target === storyModal) hideModal();
});

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') hideModal();
});

// Font size controls
fontIncrease.addEventListener('click', () => {
    if (currentFontSize < 1.8) {
        currentFontSize += 0.1;
        modalContent.style.fontSize = `${currentFontSize.toFixed(2)}rem`;
    }
});

fontDecrease.addEventListener('click', () => {
    if (currentFontSize > 0.9) {
        currentFontSize -= 0.1;
        modalContent.style.fontSize = `${currentFontSize.toFixed(2)}rem`;
    }
});

// Category filter
categoryBtns.forEach(btn => {
    btn.addEventListener('click', () => {
        categoryBtns.forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentCategory = btn.dataset.category;
        renderStories();
    });
});

// Search
searchInput.addEventListener('input', renderStories);

// Dark mode toggle
themeToggle.addEventListener('click', () => {
    document.body.classList.toggle('dark-mode');
    const isDark = document.body.classList.contains('dark-mode');
    themeToggle.textContent = isDark ? '☀️' : '🌙';
});

// Initial render
renderStories();
