# 🐊 Krokodil — so'z topish rejimi (dizayn)

> Foydalanuvchilarga nomi: **🤫 Sirli so'z** (egasining talabi 2026-12-23). Koddagi nomlar (`crocodile`, `croc`) o'zgarmaydi.

Egasining talabi 2026-12-23. Manba: egasining "Krokodil bot uchun texnik topshiriq" (PDF, repo'da emas).

## Nima uchun
Mafiyadan zerikkan guruh shu botning o'zida boshqa o'yin o'ynasin. Mukofot yo'q (💵/💎 berilmaydi) —
faqat ball va reyting.

## Qoidalar (egasi tasdiqlagan)
- Guruh admini /settings → «🎮 O'yin: Mafiya / 🐊 Krokodil» bilan almashtiradi. Bir guruhda bir vaqtda faqat
  bittasi: krokodil yoqiq guruhda mafiya buyruqlari ishlamaydi va aksincha. Mafiya ro'yxati/o'yini ochiq
  bo'lsa krokodilga, krokodil raundi ketayotganda mafiyaga o'tib bo'lmaydi.
- Almashganda guruhning «/» menyusi o'sha o'yin buyruqlariga almashadi (`setMyCommands`,
  `BotCommandScopeChat`; mafiyaga qaytganda guruh menyusi o'chiriladi va umumiy mafiya menyusi chiqadi).
- Raund: /start bosgan odam boshlovchi. Bot so'z tanlaydi; «👀 So'zni ko'rish» (faqat boshlovchiga alert),
  «⏭ Yangi so'z» (cheklovsiz; egasi 2026-12-23). Qolganlar chatga yozadi; xabar faqat so'zning o'zi bo'lsa to'g'ri.
  Birinchi to'g'ri javob g'olib (bitta). G'olibga «🖐 Boshlovchi bo'lishni xohlayman!» tugmasida 5 soniya
  ustunlik, keyin tugmani birinchi bosgan boshlovchi bo'ladi. Raund 5 daqiqa; topilmasa so'z e'lon qilinadi.
- Boshlovchi so'zni yoki o'zagini yozsa raund bekor, ball yo'q.
- /stop — boshlovchi yoki guruh admini (bot egalari ham).
- Solishtirish: katta-kichik harf, bo'shliq, tinish belgilari, apostrof turlari (o' oʻ o’ o‘, apostrofsiz ham)
  hisobga olinmaydi; kirillcha yozilgan o'zbekcha javob lotinga o'giriladi.
- Ismi bo'sh/ko'rinmas belgilardan iborat o'yinchi «O'yinchi».
- Reyting: topganga 1, so'zi topilgan boshlovchiga 1 (alohida), chatlar — o'ynalgan raundlar soni.
  TOP-25, davr: kun / hafta / oy / hamma vaqt (Toshkent). /rating /globalrating /chatrating /mystats.
- So'zlar: ~1000 o'zbekcha (lotin), takrorlanmaydigan; bir chatda ro'yxatdagi hamma so'z bir marta chiqmaguncha hech biri qaytmaydi (egasi 2026-12-23; avval oxirgi 200 ta edi).
  Panelda (Iqtisod, faqat egasi) ro'yxatni ko'rish/qo'shish/o'chirish.

## Qanday quriladi (A yo'li — tanlangan)
Alohida `crocodile.py` moduli, o'z routeri `handlers.router`dan oldin. Holat xotirada + `croc_rounds`
jadvalida (bitta replika; bot qayta ishga tushsa raund davom etadi). Redis/Docker Compose kerak emas.
Taxminlar `handlers.on_group_message` ichida tekshiriladi (moderatsiya avval ishlaydi).

## Kiritilmaganlar (keyingi bosqich)
Ko'p tillik (/language), premium (o'z so'zi, dizlayk, reyting tozalash), layklar.
