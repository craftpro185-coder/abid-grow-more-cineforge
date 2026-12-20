# YouTube Auto-Upload Setup — Roman Urdu Guide

Abid bhai, ye setup **ek dafa** karna hai, taqreeban 10 minute lagenge, aur
bilkul **free** hai. Is ke baad CineForge render ke baad video khud aap ke
YouTube channel par upload kar dega — title, description, tags aur thumbnail
ke saath, schedule par bhi.

**Zaroori baat pehle:** Client ID aur Client Secret aap ke **apne** Google
account se baneinge. Ye sirf aap ke laptop ki local `.env` file mein save
hotay hain, kahin bheje nahi jatay, aur tool ki screen par dobara show bhi
nahi hotay. Ye kisi ke saath share na karein — Muse ko bhi nahi bhejne.

---

## Step 1 — Google Cloud project banayein

1. Browser mein kholein: <https://console.cloud.google.com/>
2. Usi Google account se login karein jis par aap ke YouTube channels hain.
3. Upar project wale dropdown par click karein → **New Project**.
4. Project name likhein: `CineForge` → **Create**.
5. Project ban jaye to wohi project select rakhein (upar naam `CineForge`
   nazar aana chahiye).

## Step 2 — YouTube Data API v3 enable karein

1. Left menu (☰) → **APIs & Services** → **Library**.
2. Search mein likhein: `YouTube Data API v3`
3. Us par click karein → **Enable** dabayein.

## Step 3 — OAuth consent screen set karein

1. Left menu → **APIs & Services** → **OAuth consent screen**.
2. User type: **External** chunein → **Create**.
3. App name: `CineForge`, User support email: apna email,
   Developer contact email: apna email → **Save and Continue**.
4. Scopes wale page par kuch add kiye baghair **Save and Continue**.
5. **Test users** wale page par **Add Users** karke **apna wohi Google
   email** add karein jis se channel login kareinge → **Save and Continue**.
   - Ye step lazmi hai, warna login par "access blocked" error aayega.
   - Note: App "Testing" mode mein rahegi, ye bilkul theek hai — ye sirf
     aap ke apne istemal ke liye hai. Testing mode mein login taqreeban
     har 7 din baad dobara karna par sakta hai (tool khud bata dega,
     bas dobara **Connect YouTube** dabana hoga).

## Step 4 — Desktop Client ID aur Secret banayein

1. Left menu → **APIs & Services** → **Credentials**.
2. Upar **+ Create Credentials** → **OAuth client ID**.
3. Application type: **Desktop app** chunein. Name: `CineForge Desktop`.
4. **Create** dabayein. Ek window khulegi jis mein **Client ID** aur
   **Client Secret** nazar aayenge. Dono copy karke mehfooz jagah rakh lein
   (ya window khuli rehne dein, agla step abhi kar lein).

## Step 5 — CineForge Settings mein paste karein

1. CineForge kholein (start par double-click).
2. Neeche **Settings — Free API Keys** kholein.
3. **YouTube Auto-Upload** wale hisay mein:
   - **Google OAuth Client ID** paste karein
   - **Google OAuth Client Secret** paste karein
4. **Keys Save Karein** dabayein. Upar "✅ Client ID/Secret lagay hue hain"
   aa jana chahiye. (Values screen par dobara nazar nahi aayengi — yehi
   hifazat hai.)

## Step 6 — Channel banayein aur YouTube connect karein

1. Tool ke upar **Mere Channels** mein **+ Naya channel add karein**:
   naam, niche, editing style, language, voice, rozana schedule time
   (masalan `18:00`), privacy aur auto-upload on/off set karke
   **Channel Save Karein**. Aise hi teeno channels bana lein (max 3).
2. Channel card par **▶️ Connect YouTube** dabayein.
3. Browser mein Google login khulega — **usi account** se login karein
   jis ka ye channel hai. Agar account par ek se zyada channels hain to
   sahi channel chunein.
4. "Google hasn't verified this app" wali warning aaye to
   **Advanced** → **Go to CineForge (unsafe)** dabayein.
   Ye warning is liye aati hai ke app aap ki apni banayi hui hai aur
   Google se verified nahi hai — ye aap ka apna setup hai, aage barhein.
5. **Allow / Continue** dabayein. "YouTube connect ho gaya!" wala page
   aaye to tab band karke CineForge par wapas aayein — channel card par
   **▶️ YouTube: (channel ka naam)** nazar aana chahiye.
6. Har channel ke liye yehi karein (har dafa usi channel walay account se
   login karein).

## Step 7 — Upload kaise hoga

- **Auto-upload:** Video banatay waqt Step 1 mein channel chunein aur
  "Render ke baad YouTube upload bhi karein" on rakhein. Render khatam
  hotay hi upload shuru ho jayega, progress log aur avatar par nazar
  aayega, aur aakhir mein YouTube link mil jayega.
- **Manual upload:** Pehle se bani video ke liye neeche
  **Tayyar Videos** kholein, channel select karein, video ke saamne
  **▶️ Upload** dabayein.
- Title video ke title se, description script ke shuru se, tags niche/
  style/channel se, aur thumbnail pehli thumbnail se khud lag jayega.

---

## Quota — rozana kitni uploads?

YouTube Data API v3 ki default quota **10,000 units rozana** hai aur ek
video upload taqreeban **1,600 units** leta hai. Matlab taqreeban
**6 uploads roz** (teeno channels mila kar, kyunke quota project ki hai).

- Quota khatam ho jaye to tool saaf bata dega; video laptop par mehfooz
  rehti hai, agle din dobara upload kar lein. Quota rozana Pacific time
  (America) ki aadhi raat ko reset hoti hai.
- Zyada uploads chahiye hon to Google Cloud Console mein
  **APIs & Services → YouTube Data API v3 → Quotas** se quota barhanay ki
  request bhej sakte hain (Google review karta hai, waqt lag sakta hai).
- Ek hi video baar baar upload na karein — har upload quota khata hai aur
  duplicate videos channel ke liye achi nahi hotin.

## Privacy ki salah (lazmi parhein)

- **Default privacy Private rakhein.** Video pehle sirf aap ko nazar
  aayegi — title, thumbnail, captions aur facts check karke phir
  YouTube Studio se public karein. Ghalti pakri jaye to channel mehfooz.
- **Schedule** set ho to video private upload hoti hai aur set kiye hue
  waqt par khud public ho jati hai (ye YouTube ka apna rule hai).
  Schedule se pehle Studio mein ek nazar dekh lena behtar hai.
- **Public** seedha tabhi rakhein jab aap ko video par poora bharosa ho.
  Politics/news videos mein numbers aur khabar publish se pehle apne
  verified source se lazmi check karein.
- Custom thumbnail lagane ke liye channel ka **phone number verified**
  hona chahiye (YouTube Studio → Settings → Channel → Feature
  eligibility). Thumbnail na lagay to tool bata dega, video phir bhi
  upload ho jayegi.

## Masla aaye to

| Masla | Hal |
|---|---|
| "Access blocked / app not verified" par ruk gaya | Step 3 mein apna email **Test users** mein add karein, aur login par **Advanced → Go to CineForge** dabayein |
| "Connect nahi hua / dobara Connect karein" | Login purana ho gaya hai (testing mode mein ~7 din). Channel card par dobara **Connect YouTube** dabayein |
| "Quota khatam" | Rozana ~6 uploads ki limit poori ho gayi. Kal try karein ya quota request bhejein |
| Ghalat channel connect ho gaya | Card par **YouTube Disconnect** dabayein, phir sahi account/channel se dobara Connect karein |
| Client ID/Secret ghalat paste ho gaya | Settings mein sahi values dobara paste karke Save karein (purani badal jayengi) |

**Aap ko Muse ko kuch bhejne ki zaroorat nahi** — na Client Secret, na
password. Sirf ye bata dein ke channel card par "▶️ YouTube: (naam)"
nazar aaya ya kahan rukay, screenshot bhej dein, wahin se guide kar dunga.
