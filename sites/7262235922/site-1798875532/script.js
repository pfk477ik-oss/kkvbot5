document.addEventListener("DOMContentLoaded", function () {
    const testBtn = document.getElementById("testBtn");
    const resultMessage = document.getElementById("resultMessage");
    let clickCount = 0;

    testBtn.addEventListener("click", function () {
        clickCount++;
        resultMessage.textContent = "تم اختبار JavaScript بنجاح! عدد الضغطات: " + clickCount;
    });
});
