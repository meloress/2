# Admin panel — noldan, yangi (dizayn)

Egasining talabi 2027-01-01: panel 0 dan, kreativ, qulay va funksional; hozirgi funksiyalarning birortasi
yo'qolmasin; rol va ruxsatlar; tasdiqlash va jurnal. Reja shu kuni tasdiqlangan («ha, hammasi bilan»), bitta tuzatish
bilan: **panelga hozirgidek bot chatining pastidagi ko'k «Admin panel» tugmasi orqali kiriladi.**

## Nima uchun
Eski panel kompyuter uchun qilingan: telefonda jadval va uzun sahifalar, 5 bo'limga sig'ishtirilgan 20 xil ish,
adminga faqat «hammasi yoki hech narsa» huquqi. Egasi panelni asosan telefonda, Telegram ichida ochadi.

## Maqsadlar
- Telefonda bir qo'l bilan ishlaydi; kompyuterda ham to'liq.
- Eski paneldagi hamma funksiya + 6 yangi (pastda).
- Har sahifada «Orqaga» va «Bosh menyu», uzun ro'yxatlar 20 tadan, xavfli amal eski va yangi qiymat bilan tasdiqlanadi.
- Har bir o'zgartirish jurnalda: kim, qachon, nima (botdagi admin buyruqlari ham).

## Maqsad emas
Kirish himoyasi va pul hisobi qayta yozilmaydi (sinalgan). Yangi kutubxona, build bosqichi, Alembic yo'q.
Ro'yxatlarni faylga yuklab olish — keyin.

## Yo'llar
1. **Shu jarayonda, build'siz, mini ilova + brauzer, sahifalar noldan (tanlandi).** Kirish, CSRF, bitta replika o'z
   o'rnida; yangi frontend ES modullarda.
2. Bot ichidagi tugmali panel — jadval, grafik va qidiruvga yaramaydi.
3. Alohida servis (React va b.) — ikkinchi deploy, jonli o'yinlar esa bot xotirasida; foydasi yo'q.

## Menyu
| Bo'lim | Ichida |
|---|---|
| Bosh sahifa | e'tibor kerak, jonli stollar, raqamlar (bugun / 7 kun / 30 kun / hammasi), 14 kunlik grafik, g'alaba balansi, oxirgi amallar; ikkinchi varaq — O'yin tahlili |
| Foydalanuvchilar | qidiruv va filtrlar; Shubhali o'tkazmalar; profil: Umumiy, Balans, Buyum va Pro, O'yinlar, Pul harakati, Jurnal |
| Guruhlar | Jonli o'yinlar, Barcha guruhlar; guruh: Umumiy, Sozlamalar, O'yinchilar, O'yinlar |
| Xabarlar | Yangi xabar (kimga → matn → ko'rish → tasdiqlash), Tarix |
| To'lovlar | Kutayotgan cheklar, Barcha to'lovlar, Tushum |
| Do'kon | Narxlar, Mukofotlar |
| Jurnal | admin, amal va sana bo'yicha filtr |
| Sozlamalar | Adminlar, Kartalar, So'zlar, Sinov guruhlari, Para qulfi, Zaxira, Ko'rinish |

Telefonda pastki panel: Bosh, Odamlar, Guruhlar, Xabar, Yana. Bitta qidiruv maydoni odam, guruh va to'lov raqamini
(TOP-123) topadi.

## Rollar va ruxsatlar
Ruxsat kalitlari (`panel.PERMS`): `ban`, `games`, `groups`, `balance`, `messages`, `payments`, `shop`.

| Rol | Kalitlar |
|---|---|
| `owner` Bosh admin (ADMIN_IDS) | hammasi + faqat o'ziga: adminlar, kartalar, so'zlar, sinov guruhlari, para qulfi, zaxira, sinov qutisi |
| `manager` Menejer | 7 tasi |
| `moderator` Moderator | `ban`, `games` (hozirgidek) |
| `cashier` Kassir | `payments` |
| `viewer` Kuzatuvchi | yo'q |

- Statistika, odamlar, guruhlar, do'kon narxlari, xabarlar tarixi va jurnalni hamma admin ko'radi (hozirgidek).
- `panel_admins.perms` — shu admin uchun o'zgartirilgan kalitlar; bo'sh (NULL) bo'lsa roldagi standart.
- Bosh admindan boshqa hech kim o'ziga pul/olmos/buyum/Pro bera olmaydi va o'zi to'lagan yoki o'ziga tushadigan
  to'lovni tasdiqlay olmaydi.
- Eski kod yangi bazada: noma'lum rol (`manager`, `cashier`) — kirish yo'q (xavfsiz tomonga).

## Yangi funksiyalar
1. **To'lovlar.** Chek rasmi panelda (bot orqali olinadi, faqat haqiqiy JPEG/PNG/WEBP ko'rsatiladi; PDF va boshqa fayl —
   «Chekni botda ochish»: bot uni adminning shaxsiy chatiga yuboradi). Tasdiqlash / 3 xil rad etish — botdagi bilan bitta
   funksiya (`handlers.decide_order`), ikki marta bosilsa bittasi o'tadi. Tushum: `payments` jadvalidan so'm (karta) va
   Stars alohida: bugun, 7 kun, shu oy, o'tgan oy, jami, 30 kunlik grafik.
2. **E'tibor kerak**: kutayotgan cheklar; bot admin bo'lmagan, lekin oxirgi 30 kunda o'yin bo'lgan guruhlar; 48 soat
   ichida uzilib qolgan tarqatma; (egasiga) bugungi zaxira kelmagan bo'lsa.
3. **O'yin tahlili** (7 kun / 30 kun / hammasi): rol bo'yicha g'alaba foizi (💞 va ⚪⚫ o'yinlarsiz, `/testgame`siz),
   kun soatlari bo'yicha o'yinlar, 30 kunlik faol o'yinchilar.
4. **Tarqatma**: vaqtini belgilash (Toshkent, 1 daqiqadan 30 kungacha; bot o'chiq bo'lib 1 soatdan ko'p kechiksa —
   yuborilmaydi, «E'tibor kerak»ka chiqadi), uzilganini davom ettirish (olganlarga qayta bormaydi), 48 soat ichida
   hammadan qaytarib olish, bitta odam yoki guruhga xabar (o'sha oyna, tarixda ko'rinadi).
5. **Vaqtinchalik ban**: 1 kun / 7 kun / butunlay; muddati tugasa bir daqiqa ichida o'zi ochiladi, jurnalga «Bot» yozadi.
6. **Shubhali o'tkazmalar** (7 / 30 kun): bitta odamga ko'p hisobdan kelgan pul/olmos — nechta odam, qancha, ulardan
   nechtasi deyarli o'ynamagan (3 tadan kam o'yin).

Yo'l-yo'lakay tuzatiladi: minusdagi balansga pul qo'shib bo'lmasligi; botdagi `/ban /unban /give /broadcast /backup
/cheklar /kick /testgame /giftdemo` va chek qarorlari jurnalga yoziladi; `/broadcast` avval ko'rinish va tasdiq so'raydi;
guruhning 20 ta sozlamasi ham panelda; 🤫 Sirli so'z raundlari statistikada va jonli ro'yxatda (so'zi ko'rsatilmaydi).

## Baza
Faqat qo'shiladi, hech narsa o'chmaydi: `users.ban_until`, `panel_admins.perms`, `broadcasts.media` (rasm file_id yoki
nusxa manbai), `broadcasts.send_at`, `broadcasts.recalled`, jadval `broadcast_msgs(bid, chat_id, msg_id)` — kimga yetgani
(3 kundan keyin tozalanadi). Ustunlar `db.COLUMNS` orqali. Deploydan **oldin** egasi eski versiyada `/backup` yuboradi.

## Xavfsizlik
Oldingidek: imzoli bir martalik havola yoki Telegram initData, HttpOnly cookie, X-CSRF + Origin, har so'rovda rol bazadan.
Yangi: har bir o'zgartiruvchi manzil o'z kaliti bilan (`need(req, "balance")`), test matritsasi hamma manzilni
hamma rol bilan tekshiradi. CSP'dan Google Fonts olib tashlanadi (shriftlar o'zimizda). `innerHTML` yo'q.

## Ko'rinish
Botning o'z tili — sovg'a sahifasidagi «Kun va Tun» plakatlari. Har bo'lim tepasida bitta to'liq rang maydoni, ulkan
ixcham yozuv (Big Shoulders 900) va shu bo'limni «boshqaradigan» qahramon; pastda tinch, neytral ro'yxatlar
(Commissioner). Boldlik faqat shu tasmada.

| Bo'lim | Rang | Qahramon |
|---|---|---|
| Bosh sahifa | qizil `#E3121F` | kun / tun (soatga qarab) |
| Foydalanuvchilar | sariq `#FFB21A` | Komissar |
| Guruhlar | archa `#0B3B2E` | shahar |
| Xabarlar | ko'k `#3FA2FF` | Jurnalist |
| To'lovlar | yashil `#1FC57F` | Konchi |
| Do'kon | binafsha `#A873FF` | Aferist |
| Jurnal | siyoh `#120608` (Tunda qor `#EEF1F4`) | Donishmand |
| Sozlamalar | qor ko'k-kulrang `#C5D0DA` | Qorovul |

Esda qoladigan element — **stol**: jonli o'yin aylana o'tirgan o'rinlar bo'lib ko'rinadi, o'lganlar so'ngan, markazda faza
va qolgan vaqt. Mavzu: Kun / Tun / Avto. Ichki ro'yxatlar Telegram sozlamalaridek: telefonda chetdan chetga oq bloklar,
soya va bir xil «kartochka»larsiz. Telegramning o'z «orqaga» tugmasi ham ishlaydi.

## Chekka holatlar
Ruxsatsiz rol har manzilda 403; menejer o'ziga pul; minus balans; ban muddati tugashi; o'tgan vaqtga jadval;
uzilgan tarqatmani davom ettirish; 48 soatdan eski xabar; bot va panelda bir vaqtda tasdiqlash; qabul qiluvchisi yo'q
buyurtma; rasm bo'lmagan chek; ismida HTML, RTL yoki 128 belgi; sahifa raqami chegaradan tashqarida; o'yin/raund
ketayotganda o'yin turini almashtirish; eski baza → yangi kod va yangi baza → eski kod (SQLite va Postgres).

## Eski panelda bor edi (hammasi qoladi)
Kirish sahifasi, `/panel`, ko'k tugma, 12 soatlik sessiya, chiqish, `/` bilan qidiruv · davrli raqamlar, 14 kunlik grafik,
jamoalar balansi va maslahat, jonli o'yinlar, oxirgi amallar · foydalanuvchi qidiruvi, 5 filtr, profil (ID nusxa, havola,
holat, unvon, para, sanalar, balans, buyumlar va yoqilganligi, Pro, nickname, o'yinlar, o'tkazmalar), balans ±, buyum ±,
Pro berish/uzaytirish/olish, 🎁 sinov qutisi, nickname o'chirish, ban · tarqatma (3 auditoriya, format tugmalari, rasm, 6
tugma, jonli ko'rinish, o'zimga sinov, to'xtatish, tarix) · jonli o'yin rollari va to'xtatish, guruh qidiruvi, huquq
filtri, saralash, guruh sahifasi (egasi, havola, huquq, a'zolar, o'yinlar, TOP o'rni, top o'yinchilar, ulushlar, donatlar),
sozlamalar, guruhdan chiqish · mukofotlar, narxlar, sotuvdan olish, olmosli narxlar, 29 rol narxi, kartalar, para
qulfi, so'kinish so'zlari, sinov guruhlari, Sirli so'z so'zlari, adminlar, jurnal (kirish qurilmasi nomi bilan).

## Ish davomida qabul qilingan qarorlar
Rejada aniq yozilmagan joylar. Har birida: nima, nega, buning narxi.

**Xabarlar**
- Vaqti belgilangan xabar 1 daqiqagacha kechikib ketadi: alohida tsikl o'rniga daqiqalik umumiy tsikl bor.
- Har bir odam yuborishdan **oldin** yozib qo'yiladi. Bot aynan shu soniyada o'chsa, o'sha bitta odam «xato» bo'lib qoladi:
  unga ikkinchi marta bormaydi, borgan bo'lsa qaytarib ham olinmaydi. Internet xatosida ham qayta urinilmaydi: ikki marta
  borgandan ko'ra yaxshi.
- Eski versiya yuborgan xabarlar davom ettirilmaydi va qaytarib olinmaydi: kimga borgani yozilmagan.
- Qaytarib olish boshlangan xabar boshqa davom ettirilmaydi. O'chmay qolganlari bo'lsa, tugma yana bosiladi.
- Adminlikdan (yoki «Xabarlar» huquqidan) ayrilgan odamning kutayotgan xabarlari bekor bo'ladi; ketayotgani tugaydi yoki
  qo'lda to'xtatiladi.
- Rasm avval adminning o'z chatiga yuklanadi: hammaga shu faylning o'zi ketadi. Belgilangan xabarda nusxasi adminda qoladi.
- Guruhlarga tarqatma guruhning daqiqalik hisobiga kirmaydi (oldingidek): guruhda o'yin bo'lsa bitta xabar qo'shiladi, xolos.

**Huquqlar**
- Jurnal va xabarlar tarixini hamma admin ko'radi; «To'lovlar» huquqi yo'qlarga menyuda ham chiqmaydi.
- Menejer do'stiga pul bera oladi (jurnalda qoladi), o'ziga bera olmaydi. Nickname o'chirish «Bloklash» huquqiga kiradi.
- Huquq 15 soniya eslab turiladi: olib qo'yilgani ko'pi bilan shuncha vaqtda kuchdan qoladi.
- Jonli rollarni ko'rish bitta o'yinda har admin uchun bir marta yoziladi. O'yinda o'zi o'tirgan admin ham rollarni ko'ra oladi
  (oldingidek); kerak bo'lsa buni taqiqlash mumkin.

**Ko'rinish**
- «Guruhlar» Jonli o'yinlardan ochiladi. Kirishlar bosh sahifadagi «Oxirgi amallar»da yo'q, Jurnalda bor.
- Oynalarda qaytish tugmasi doim «Orqaga»: «Bekor qilish» bu yerda amal nomi.
- Saqlanmagan o'zgarishlar xotirada turadi: yopishda ogohlantiradi, baribir yopilsa yo'qoladi.
- Bosh sahifadagi «guruhda bot admin emas» qatoriga bot butunlay chiqarilgan guruhlar kirmaydi (ular «Chiqarilgan» filtrida);
  Telegram javobi ko'pi bilan 3 soniya kutiladi, ulgurmasa keyingi yangilanishda chiqadi.
- O'yin tahlilida 💞 va ⚪⚫ o'yinlari soatlarga kiradi, rollar foiziga kirmaydi.
- «Huquqi kam» filtri har guruhni Telegramdan so'raydi (10 daqiqa eslab qoladi): bir necha yuz guruhga yetadi.

**Ma'lumot**
- Karta raqami nazorat raqami bilan tekshirilmaydi: tasdiqlash oynasi to'liq raqamni ko'rsatadi.
- Baza saqlay olmaydigan belgi (NUL, buzuq emoji) bo'lsa, amal bajarilmaydi: aks holda pul o'zgarib, jurnali yozilmay qolardi.
- Ikki admin bitta guruh sozlamasini bir vaqtda o'zgartirsa, oxirgi bosgani qoladi.
- Eski versiyaga qaytilsa: Menejer va Kassir panelga kira olmaydi, vaqtinchalik blok o'zi ochilmaydi.
