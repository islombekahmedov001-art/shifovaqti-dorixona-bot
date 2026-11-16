# 🏥 Shifo Vaqti — Dorixonalar va Kuryerlar Dispetcherlik Boti

Ushbu Telegram boti «Shifo Vaqti» mobil ilovasi orqali bemorlar va mijozlardan kelib tushadigan dori buyurtmalarini real vaqtda qabul qilish, dorixonada tayyorlash va kuryerlar orqali yetkazib berish jarayonini boshqarish uchun maxsus yaratilgan.

---

## 🚀 1 daqiqada ishga tushirish yo'riqnomasi

### 1-qadam: Telegramda Bot ochish
1. Telegramda [@BotFather](https://t.me/BotFather) botiga kiring.
2. `/newbot` buyrug'ini yuboring.
3. Botga nom bering (masalan: `Shifo Vaqti Dorixona`).
4. Username bering (masalan: `shifovaqti_apteka_bot`).
5. @BotFather sizga bergan **API TOKEN**ni nusxalab oling.

### 2-qadam: Kutubxonalarni o'rnatish
Terminalda loyiha papkasiga kiring:
```bash
cd "/Users/iosdevcentr/Desktop/ShifoVaqti_Dorixona_Bot"
pip install -r requirements.txt
```

### 3-qadam: Botni ishga tushirish
Tokenni kiritib botni yoqing:
```bash
BOT_TOKEN="sizning_bot_tokeningiz" python3 bot.py
```
*(yoki `.env.example` faylini `.env` deb qayta nomlab, ichiga tokenni yozib qo'yishingiz mumkin)*

---

## 🌟 Bot qanday ishlaydi?

1. **Yangi buyurtma kelganda:**
   * Botga darhol to'liq chek keladi:
     * 🏷 **Buyurtma ID:** `#SHIFO-1024`
     * 👤 **Mijoz:** Ism va telefon raqami
     * 📍 **Manzil va GPS:** Bir bosishda xaritada ochish havolasi
     * 💊 **Dorilar:** Har bir dorining nomi, dozasi, soni va narxi
     * 💰 **Jami summa va to'lov turi:** Naqd / Click
   * Bot ostida interaktiv boshqaruv tugmalari paydo bo'ladi:
     * `[✅ Qabul qilish (Tayyorlash)]`
     * `[🛵 Kuryer yo'lga chiqdi]`
     * `[🏁 Yetkazib berildi ✅]`
     * `[❌ Bekor qilish]`

2. **Test qilish:**
   * Botga `/test_order` buyrug'ini yuboring — bot darhol namuna sifatida to'liq haqiqiy buyurtma kartochkasini yaratib beradi.

3. **Statistika va Hisobot:**
   * `[📊 Bugungi Hisobot]` tugmasini bosganda jami qabul qilingan va yetkazilgan buyurtmalar hisoboti ko'rsatiladi.
