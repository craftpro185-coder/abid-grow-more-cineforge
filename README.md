# Abid Grow More CineForge — Universal HD Video Maker (v1.0.0)

Abid ke liye banaya gaya **free** HD video maker tool.


## v1.0.0 — Nayi shuruaat, advanced level (build 400)

Version numbering dobara **1.0.0** se shuru hai. Purane v3.0.1 se is
version par aane ke liye **ek dafa manual install** lazmi hai:
`CineForge-v1.0.0-MANUAL-INSTALL.zip` ko tool ke folder mein extract
karke saari files replace kar dein (aap ki videos, `.env` keys aur
outputs mehfooz rahenge, zip mein woh hain hi nahi). Us ke baad
auto-update hamesha chalega (build number se compare hota hai:
1.0.1, 1.1.0...).

**Is version mein kya naya hai:**
- **Asal animation har scene mein:** headline alfaaz slide/pop/typewriter/
  bounce se aate hain, bullets ek ek karke, charts/counters/dot-grids
  animate hote hain, picture poori scene slow zoom/pan karti hai.
- **Captions bottom karaoke:** neeche bold safed text, kaala outline,
  jo lafz bol raha hai woh peela highlight. Center mein kabhi nahi.
- **Har scene mein infographic:** chart, stat, map, timeline, quote ya
  key-points card — khaali scene nahi.
- **Working avatar:** Abid laptop par typing karta hua, screen par
  editing timeline chalti hai, status asal pipeline step batata hai.
- **Do naye styles:** Handwritten Whiteboard (board par likhta text,
  sketch icons) aur Stick Figure Story (stick figure acting karta hai —
  chalta, bhaagta, dua karta, girta, jeetta hai).
- **Sample Video Style Learning:** Advanced mein 30s-1min sample video
  dein, naam likhein, "Style Seekho" dabayein. Tool pacing, rang,
  captions aur transitions seekh kar "Mera Style" bana dega.
- **Pictures ke zyada sources:** Flow import folder (`uploads/flow`),
  Pexels/Pixabay stock (Pixabay free key: pixabay.com/api/docs),
  Wikimedia/Openverse free photos, Gemini AI pictures (apni Gemini
  key se), illustrated panels aakhri hal. Google Flow ka API nahi hai,
  is liye Flow ki images folder mein daal dein, tool khud use karega.

## Universal tool: har qisam ki video

Ab tool sirf teen styles tak mehdood nahi. **Auto** style rakhein to tool
script parh kar khud style choose kar lega. Styles: News/Politics,
Bible/Faith, Warning Listicle, Documentary/History, Finance/Business,
Health, Story/Motivation, General.

**AI brain:** Settings mein apni free **Gemini key** (aistudio.google.com/apikey)
daal dein to tool script ko samajh kar har scene ka plan banayega — headline,
konsi picture, chart kab, lower-third naam. Sirf title dein to pehle poori
script bhi likhega. Groq key bhi chalti hai. Key na ho to rule engine script
samajhta hai — tool bina key ke bhi poora chalta hai.

**Har scene ki asal picture:** pehle Pexels stock photo (free key:
pexels.com/api), phir **bina key ke asal free photos** Wikimedia Commons
aur Openverse se (internet chahiye), phir free AI picture, aakhir mein
tool ke illustrated panels. Advanced mein picture source badal sakte
hain. Pictures cache ho jati hain, dobara nahi banti. Free photos ke
credits output folder ki `picture-credits.txt` mein milte hain — publish
karte waqt woh credits video description mein shamil karein.

**Editing sab kuch:** animated infographics (charts grow, counters count,
dot grids, donut, map pins, timeline), kinetic headline, lower-third,
intro/outro avatar sting, subscribe end card, smooth transitions
(fade/slide/wipe — black dip nahi), SFX (whoosh/pop/ding), VFX (zoom,
color grade, vignette, grain, particles), background music option,
captions SRT + burn. Har cheez ka switch Effects row mein hai.

**Sachai wali limits:**
- Gemini/Pexels free quota har key ki apni hoti hai — team ka har banda
  apni free key lagaye, ek key 200 channels ke liye kaafi nahi hogi.
- AI pictures ki free limit khatam ho sakti hai (402 error); tab tool
  asal free photo ya illustrated panel laga deta hai, video rukti nahi.
- Charts sirf asal numbers par bante hain jo script mein hon. Saal (2020)
  kabhi vote chart nahi banega. Phir bhi publish se pehle facts check
  karna team ki zimmedari hai.
- Animation frame-sequence se banti hai, is liye render pehle se thoda
  zyada waqt lega. Nvidia GPU ho to Advanced mein NVENC on kar dein.

---

## ⭐ Naya 3-step workflow (v2.2 — team ke liye yehi hai)

**Pictures team ne nahi deni, na hi Abid ne.** Sirf ye 3 kaam karein, baaki sab tool khud karega:

1. **Script dein** — box mein paste karein ya `.txt` file select karein. Title khaali chhor dein to script ki pehli line se khud ban jayega.
2. **Voiceover dein** — apni audio file (mp3/wav/m4a) drag-drop ya select karein, play karke sun bhi sakte hain. Audio na dein to tool khud voiceover bana dega (English/Spanish/German, male/female).
3. **Editing style chunein** — Auto rakhein ya apna style chunein, phir **Video Banao** dabayein.

Us ke baad sab automatic hai: visuals, illustrated characters, backgrounds, charts/infographics, captions (SRT + burn option), thumbnail ke 3 variants, aur 1920×1080 HD render. Script se tool khud headline, vote numbers, bare stats, scripture references aur thumbnail ke 3–5 alfaaz nikaal leta hai. Voiceover audio ho to video ki lambai bilkul audio jitni hogi aur scenes/captions script ke alfaaz ke hisaab se audio par align honge (captions takreeban timing par hain — lafz-ba-lafz sync nahi). Reference images sirf Advanced options mein hain, bilkul optional.

**Batch (kai videos ek saath):** CSV columns `script_file,voiceover_file,preset,title` — script aur voiceover files tool ke folder ya `uploads` folder mein rakhein, har row ek video banegi.

Purana tareeqa bhi mojood hai — sirf topic dein, aur tool khud banata hai:

- ✍️ **Script** (auto, ya apni script paste karein)
- 🎙️ **Voiceover** — English / Spanish / German, male ya female
- 🎞️ **Motion graphics + infographic scenes** (reference images par Ken Burns zoom/pan motion)
- 💬 **Captions** — SRT file + video mein burn karne ka option
- 🖼️ **Thumbnail** — 1280×720 ke 3 alag variants
- 📺 **Final video** — 1920×1080 Full HD MP4
- 📦 **Batch queue** — CSV se kai videos ek ke baad ek, har channel ka alag folder (team ke liye)

Sab kuch **aap ke apne laptop par** chalta hai. Koi monthly fees nahi, koi paid API nahi.


---

## 🎨 v2.0 — Teen Channel Style Presets (naya!)

Tool khulte hi sab se upar **preset cards** nazar aayenge. Channel ki type ke hisaab se ek chunein — script ka structure, scene design, thumbnail, captions aur extra files, sab usi style mein banenge:

| Preset | Kis channel ke liye | Style kaisa hoga |
|---|---|---|
| 📖 **Bible / Faith Teaching** | Bible, Christian wisdom, motivation | Parchment (halka beige) background, ek side illustrated panel, doosri side bara handwritten text, scripture reference, sakoon wala teaching tone, **chapters.txt** file |
| ⚠️ **Warning Listicle** | "NEVER / DANGEROUS" warning videos | Beige background, pencil-sketch stick figures, laal warning rang, channel watermark + aap ka avatar logo har scene mein, numbered warnings, **chapters.txt** |
| 🗞️ **US Politics Explainer** | US politics, Congress/Senate numbers | Newspaper style slides, vote-count bar chart, 100-seat dot chart, timeline card, bare numbers, **description.txt + sources.txt** |
| 🎬 **General** | Baaki har niche (purana v1 style) | Dark motion graphics, channel color branding |

### Title formulas (examples — apne topic par lagayein)
- **Bible/Faith:** "How to Walk with God Every Day" · "5 Habits of a Strong Christian" · "If You Do This Every Morning…"
- **Warning:** "7 DANGEROUS Things Christians Do…" · "NEVER Allow These 5 People…" · "How to Spot an Evil Person"
- **Politics:** "98-1 Senate Vote Shocks Washington" · "56-44 — Now the Court Steps In" · "House Passed the Bill 344-74 — Then Everything Changed"

### 🖼️ Thumbnail formula (v2.2 — AI illustrated characters ke saath)
Thumbnail par **poora title kabhi nahi** likha jata. Sirf **3–5 bare alfaaz**, bohat bare condensed caps mein, taake mobile par chhoti screen mein bhi parha jaye. Tool title se khud hook nikaalta hai (masalan "7 Dangerous Things Christians Do at Funerals" → **NEVER DO THIS! / AT FUNERALS**). UI mein **"Thumbnail text (3–5 words)"** wala box bhi hai: khaali chhorein to auto suggestion lagegi (topic likhte hi neeche suggestion nazar aayegi), ya apne 3–5 alfaaz likh dein. Batch CSV mein bhi `thumb_text` column de sakte hain.
- **Bible/Faith:** parchment background, bara robed character + pareshan aadmi, kaala text, **sirf ek lafz laal** (masalan GOD). Koi chhota text/badge nahi.
- **Warning:** beige kamra, laal robe wala character ungli upar, pareshan aadmi, chhota stick-figure mascot kitaab ke saath, bara laal teer, aur key phrase **safed text laal box** mein. "NEVER" taqreeban har thumbnail mein.
- **US Politics:** upar cream banner mein kaala + laal bara text aur **bara number** (masalan 98-1), neeche Capitol ke saamne do suited figures aamne saamne, FILES folder / gavel / laal X wala document. Kisi asal shakhs ka chehra nahi banta.
- Har preset ke **3 variants** milte hain — alfaaz ka zor, layout aur character pose teeno alag.
- Characters ab **AI-illustrated sprites** hain (robed figure, pareshan aadmi, laal robe wala warning character, do suited politicians) — tool ke andar mojood hain, team ko koi picture nahi deni. Reference image Advanced mein dein to woh panel ke tor par lag sakti hai, lekin zaroori bilkul nahi.

### ⚠️ Politics preset — FACT-CHECK LAZMI HAI
Tool script, charts aur thumbnail bana dega, lekin **har number, date aur khabar publish karne se pehle verified source se check karein.** Output folder mein `sources.txt` checklist milegi — ek banda har daaway ke saamne source link likh kar tick kare, phir hi upload karein. Ghalat khabar channel ko nuqsan de sakti hai.

### Scripture references
Bible/Warning preset mein reference placeholders aate hain (masalan Psalm 27:1). **Publish se pehle verse apni Bible se verify karein** aur apne topic ke hisaab se sahi reference lagayein. Apni script paste karein to references bhi aap ke apne honge — sab se behtar tareeqa yehi hai.

### Sachai wali baat (presets ki limits)
- Bible preset ki "illustration" Pillow se bani soft graphic panel hai (sunrise, hills, open book) — asal AI painting nahi. **Reference images upload karein** to panel mein wohi tasaveer lag jayengi, look bohat behtar ho jayega.
- Warning preset ke stick figures simple line drawings hain — yehi us style ki pehchan hai.
- Basic (bina key) script template structure hai. Publish quality ke liye free Gemini/Groq key lagayein ya apni script paste karein.

### v1.2 se v2.0 par aana
1. v2.0 zip ko **naye folder** mein extract karein (purana folder abhi delete na karein).
2. Naye folder mein `start.bat` double-click karein — setup khud ho jayega.
3. Demo test karke confirm karein, phir purana folder delete kar sakte hain.
4. Agar purane folder mein `.env` file mein API keys save ki thin, to woh `.env` file naye folder mein copy kar lein — keys dobara nahi lagani parengi.
5. Purani videos `outputs` folder mein hain, woh delete nahi hongi jab tak aap khud na karein.


---

## 🔄 Update system — poori zip dobara download nahi karni!

v2.0 se tool mein **one-click updater** hai. Har fix/feature par poori zip extract nahi karni paregi:

1. Muse chat mein ek **chhoti si update file** bhejega (masalan `CineForge-Update-v2.0.1.zip`).
2. Tool kholein, neeche **"🔄 Update"** wale hisse mein woh file select karein.
3. **"Update file lagayein"** dabayein.
4. Tool khud check karega ke file asal CineForge update hai, purani files ka **backup** `backups/` folder mein rakhega, aur sirf changed files replace karega.
5. Message aayega: **"Update ho gaya, tool band karke start.bat dobara chalayein."** Bas wohi karein.

**Mehfooz cheezein:** Update kabhi aap ki `.env` (API keys), `outputs/` (videos), `.venv/`, `bin/` (FFmpeg) ya `assets/avatar.png` ko touch nahi karta. Avatar sirf tab badlega jab update mein saaf likha ho ke naya avatar shamil hai. Ghalat/random zip select karein to tool Roman Urdu mein wajah bata kar reject kar dega, kuch change nahi hoga.

**Sachai wali baat:** Asal auto-update GitHub repo se hota hai (neeche guide hai). Manual update-file wala tareeqa fallback hai — internet na ho ya GitHub down ho to woh kaam aayega.

### 🌐 GitHub auto-update (ab asal mein auto hai — v2.0.1)
Tool ab **seedha GitHub repo se** update hota hai. **GitHub Release banane ki zaroorat nahi** — Muse naya code repo ki `main` branch par push karega, aur tool khud check karke aap ko bata dega.

**Abid ka repo (pehle se tool mein set hai, kuch type nahi karna):**
`craftpro185-coder/abid-grow-more-cineforge` (PUBLIC repo)

**Kaise kaam karta hai:**
1. Tool khulte hi khud GitHub repo ki `VERSION` file check karta hai aur sirf **batata** hai ke naya version hai ya nahi.
2. Naya version ho to **"⬆️ Update karein (confirm)"** button aayega. Ek click par tool repo se naya code download karke khud laga dega — poori zip dobara extract nahi karni, folder bhi nahi badalna.
3. Code tabhi badalta hai jab aap khud confirm karein. Koi GitHub password/token kabhi nahi manga jayega.
4. Update se pehle purani files ka **backup** `backups/` mein ban jata hai. Aap ki `.env` (API keys), `outputs/` (videos), `.venv/`, `bin/` (FFmpeg) aur `assets/avatar.png` kabhi touch nahi hotay.
5. Update ke baad tool band karke `start.bat` dobara chalayein — naya version chal jayega.

**Team ke liye:** Har member ke tool mein yehi repo pehle se set hai. Muse jab naya version GitHub par push karega, sab ko aglay start par khabar mil jayegi aur har banda ek click mein update kar lega.

**Avatar note:** GitHub repo mein photo (binary file) nahi ja sakti, is liye Abid ka avatar `assets/avatar.png.b64` (text) ki shakal mein repo mein hai. Tool pehli dafa khulte hi us se `assets/avatar.png` khud bana leta hai. Aap ki asal photo kabhi overwrite nahi hoti.

⚠️ **Public repo ka matlab hai tool ka code sab ko nazar aayega.** Is liye repo mein sirf tool ki code files hain — `.env` (API keys), videos aur personal files kabhi repo mein upload na karein (`.gitignore` inhein rokta hai).

**Muse / team lead ke liye — naya version publish karna:**
1. Changed files repo mein push karein, saath `VERSION` file mein naya number (masalan `2.0.2`) aur `update_manifest.json` mein wohi version, notes aur file list (SHA-256 ke saath) update karein.
2. Bas. Release banane ki zaroorat nahi — sab ke tool khud naya version dekh lenge.
3. Agar kabhi manual update file bhejni ho to purana tareeqa bhi mojood hai (neeche dekhein).

**Security rules (lazmi):**
- GitHub password, OTP ya token **kabhi kisi ko share na karein** — tool ko in ki zaroorat hi nahi hai.
- `.env` file kabhi GitHub par upload na karein — us mein aap ki API keys hoti hain.
- Repo public hai, is liye us mein sirf tool ka code rakhein, personal videos/photos nahi.
- Internet na ho ya GitHub down ho to manual update file wala tareeqa hamesha backup ke tor par mojood hai.

### Team lead / Muse ke liye: update package banana
Changed files se chhoti update zip is helper se banti hai:

```bash
python make_update.py --version 2.0.1 --files app.py cineforge.py --notes "Caption fix"
```

Ye `update_manifest.json` (version + file list + SHA-256) ke saath zip bana dega. Avatar badalna ho to `--include-avatar` ke saath `assets/avatar.png` shamil karein, warna updater avatar ko reject kar dega.

## 🚀 Pehli dafa setup — sirf ek double-click

Aap ko khud kuch install nahi karna. Tool khud sab kar lega:

1. Zip extract karein.
2. **`start.bat`** par double-click karein.
3. Pehli dafa setup khud chalega:
   - **Python** na ho to winget se auto-install ki koshish hogi
   - Zaroori packages (Pillow, edge-tts) auto-install honge
   - **FFmpeg** na ho to portable version tool ke apne `bin` folder mein auto-download ho jayega (~80 MB, sirf ek dafa)
4. Browser khud khul jayega: `http://127.0.0.1:8765`
5. Pehle **"Demo (1 minute test)"** button se test video bana kar dekhein.
6. Band karne ke liye black window mein `Ctrl+C` dabayein.

> Agar Python auto-install ho, to setup kahega ke window band karke `start.bat` dobara chalayein — bas wohi karein.
> Agar kisi wajah se auto-setup ruk jaye, screen par Roman Urdu mein saaf wajah aur hal likha aayega.
> Team ke har member ko yehi folder apne computer par copy karke `start.bat` chalana hai. Har banda independent kaam karega.

### Manual tareeqa (sirf agar auto-setup fail ho)
- Python: https://www.python.org/downloads/ — install karte waqt **"Add Python to PATH"** tick karein, phir `setup.bat` dobara chalayein.
- FFmpeg: pehle `setup` dobara chalayein, woh khud do jagah (gyan.dev, phir GitHub) se download karne ki koshish karega — ek jagah fail ho to foran doosri jagah koshish hogi, lamba intezaar nahi hoga. Phir bhi na ho to https://www.gyan.dev/ffmpeg/builds/ se `ffmpeg-release-essentials.zip` download karke andar ke `bin` folder se `ffmpeg.exe` aur `ffprobe.exe` tool ke `bin` folder mein copy kar dein, phir `start` chalayein.

---

## 🎥 Video banana

1. **Topic/title** likhein (masalan: *10 Unsolved Mysteries of the Deep Ocean*).
2. **Niche** aur **channel name** likhein — output usi channel ke folder mein jayega.
3. **Language** (English/Spanish/German), **voice** (male/female) aur **length** (8/10/15/20/25 minute) select karein.
4. **Style color** choose karein — har channel ka apna color rakhein taake branding alag nazar aaye.
5. Optional: **apni script** paste karein (sab se behtar quality, bilkul free), ya **reference images** upload karein (scene backgrounds aur thumbnail mein use hongi).
6. **"Video Banao"** dabayein. Progress screen par nazar aayega.
7. Tayyar honay par video wahi play karke dekh sakte hain, aur MP4, thumbnails, SRT captions aur script download kar sakte hain.

### Output kahan milta hai?
```
outputs/
  channel-name/
    video-topic-20261219-153000/
      video.mp4          ← final HD video
      thumbnail-1.jpg    ← 3 thumbnail options
      thumbnail-2.jpg
      thumbnail-3.jpg
      captions.srt       ← captions (YouTube par upload kar sakte hain)
      script.txt         ← poori script
      scenes.json        ← scene-by-scene data
      job.log            ← is job ki poori log
      project.json       ← settings ki detail
      chapters.txt       ← Bible/Warning preset: timestamps wale chapters
      description.txt    ← Politics preset: ready description + hashtags
      sources.txt        ← Politics preset: fact-check checklist
```

### 📦 Batch queue (200+ channels ke liye)
UI ke neeche wale hisse mein CSV paste karein — har row ek video, ek ke baad ek render hogi:

```csv
topic,preset,language,voice,length,channel,niche,color
How to Walk with God Every Day,bible,en,male,10,Bible Channel,faith,#b45309
7 DANGEROUS Things Christians Do at Funerals,warning,en,male,12,Faith Warning,faith,#b91c1c
98-1 Senate Vote Shocks Washington,politics,en,male,20,US Channel,politics,#1d4ed8
10 Unsolved Mysteries of the Deep Ocean,general,en,male,10,Ocean Facts EN,documentary,#0ea5e9
```

`preset` column mein sirf ye likhein: `bible` / `warning` / `politics` / `general`. Column na ho to General style chalega.

`batch_example.csv` file mein yehi example diya gaya hai. Language codes: `en` = English, `es` = Spanish, `de` = German.

### ⚡ Nvidia GPU (NVENC)
Aap ke laptop mein Nvidia GPU hai — UI mein **"Nvidia GPU render (NVENC)"** tick karne se render tez hoga. Agar kisi system par NVENC fail ho, tool khud CPU par switch kar leta hai, video rukti nahi.

---

## 🔑 Free API keys (optional, lekin script quality ke liye recommended)

Bina kisi key ke tool poora chalta hai — lekin auto-script **"basic mode"** mein hoti hai: structured template script, jo test aur rough kaam ke liye theek hai, publish-quality ke liye nahi.

Publish-quality AI script ke liye **apni free key** lagayein (2 minute lagte hain, paisay nahi):

| Service | Free key kahan se milegi | Kis kaam ki |
|---|---|---|
| **Google Gemini** | https://aistudio.google.com/apikey | AI script writing (recommended) |
| **Groq** | https://console.groq.com/keys | AI script writing (tez) |
| **Pexels** | https://www.pexels.com/api/ | Free stock photos scene backgrounds ke liye |

**Free key banana (2 minute, koi card nahi chahiye):**
1. https://aistudio.google.com/apikey kholein aur apne Google account se login karein.
2. **"Create API key"** dabayein — key ban jayegi, copy kar lein.
3. Tool kholein, neeche **"🔑 Settings — Free API Keys"** wale hisse mein key paste karke **"Keys Save Karein"** dabayein. Bas, ek dafa ka kaam hai.

Key sirf aap ke laptop ki local `.env` file mein save hoti hai. Kahin bheji nahi jati, aur screen par dobara show bhi nahi hoti.

> ⚠️ **Keys kabhi kisi ko na bhejein** — chat mein bhi nahi, email mein bhi nahi. Key sirf aap ke laptop ki `.env` file mein rehti hai. Team ke har member ko apni alag free key banani chahiye.

### Free tiers ki sachai (200+ channels ke hisaab se)
- Free AI keys ki **roz ki limit** hoti hai. Ek key se roz kuch videos ki script banegi, 200 channels ki nahi.
- Is liye sahi tareeqa ye hai: **har team member apni free key** use kare, aur jahan mumkin ho **apni likhi script paste** karein (us par koi limit nahi).
- Voiceover (edge-tts), rendering, captions, thumbnails — ye sab local/free hain, in par koi daily limit nahi. Sirf internet chahiye voiceover ke liye.
- Ek hi account ki kai keys bana kar limit bypass karne ki koshish na karein — account band ho sakta hai.

---

## ✅ v2.0 mein kya hai, aur kya nahi (sachai ke saath)

**v2.0 mein hai:**
- Teen channel style presets (Bible/Faith, Warning Listicle, US Politics) + General style
- One-click update file system (backup ke saath, keys/videos/avatar mehfooz)
- Topic se script → voiceover → scenes → captions → thumbnail → HD MP4, poora auto pipeline
- English/Spanish/German voiceover, male/female
- Motion-graphic/infographic scene cards, reference images par Ken Burns motion, fade transitions, lower-third, progress bar
- Captions SRT + burn-in option
- 3 thumbnail variants, channel color branding
- Batch CSV queue, har channel ka alag output folder
- NVENC GPU render option, CPU fallback
- Error aaye to clear message aur `job.log` mein poori detail

**Abhi nahi hai (aagay planned):**
- True AI video animation (character animation waghera) — abhi motion graphics + image motion hai
- Reference **video** de kar frame-by-frame usi style ki copy — presets reference channels ke style par bane hain, lekin kisi ki artwork/text copy nahi hoti
- Background music / sound effects library
- YouTube par direct upload
- Team ka shared dashboard (abhi har banda apne system par kaam karta hai)

**Quality note:** Har video upload se pehle ek dafa dekh kar check lazmi karein — script ki sachai, voice ki pronunciation aur thumbnail ki spelling. 200+ channels par ek jaisi template videos YouTube ki "reused content" policy mein aa sakti hain, is liye har channel ka color, voice, topic angle aur script alag rakhein.

---

## 🛠️ Masla aaye to?

| Masla | Hal |
|---|---|
| Setup mein "Python auto-install" ke baad ruk gaya | Window band karke `start.bat` dobara chalayein — ye normal hai |
| "winget nahi hai" wala message | Upar diye gaye manual tareeqay se Python install karke `setup.bat` dobara chalayein |
| "FFmpeg nahi hai" / "FFmpeg nahi mila" | Tool band karein, tool ke folder mein **`setup`** par double-click karein aur setup mukammal honay dein (internet on rakhein) — FFmpeg khud download ho jayega. Phir **`start`** dobara chalayein. Naye version mein `start` khud bhi FFmpeg check karke setup chala deta hai |
| Setup mein "Retrying in 600 seconds" likha aa gaya | Purane version ka masla tha — v2.2.2 mein fix ho gaya hai, ab download fail ho to foran doosri jagah se koshish hoti hai. Agar abhi ruka hua hai to `Ctrl+C` dabayein, phir `N` dabayein — doosri koshish khud shuru ho jayegi |
| Voiceover silent aaya | Internet check karein. Voice ke liye internet lazmi hai; bina internet tool silent audio ke saath render kar deta hai taake kaam ruke nahi |
| Script basic/template jaisi hai | `.env` mein free Gemini/Groq key lagayein, ya apni script paste karein |
| Render slow hai | NVENC tick karein. Lambi (25 min) video mein waqt lagega — batch queue raat ko chala kar chhor dein |
| Kuch aur error | Us video ke folder mein `job.log` khol kar dekhein, error wahi likha hoga |

---

**Abid Grow More CineForge v1.0.0** — free resources par, aap ke apne laptop par. 🚀

---

## 👤 Aap ka avatar / profile picture

Tool ke upar wale hisse mein aap ke naam **"Abid Grow More"** ke saath aap ka professional avatar laga hua hai. Warning preset mein yehi avatar har scene mein chhota logo ban kar bhi aata hai.

- **Photo badalni ho** to apni square photo ko `avatar.png` naam de kar `assets` folder mein purani file se replace kar dein. Tool restart karein, nayi photo nazar aayegi.
- UI mein **"Thumbnail par mera avatar/logo watermark lagayein"** tick karne se wohi avatar har thumbnail ke corner par channel logo ki tarah lag jayega.

## v1.1.0 (build 410) — 3 Channels + Auto Upload + Heavy Editing
- Har visual max 5-6 second, har script line ki apni picture (line -> visual query -> source job.log mein), B-roll cuts har 3-5 second.
- Heavy editing: motion blur, whip pan, zoom blur, light leak, glitch/RGB split, film burn, morph dissolve, speed ramp, kinetic text, callout arrows/circles, 3D parallax/tilt, paint bucket fill, whiteboard draw-on. Sab Full HD 1920x1080.
- Avatar Muse jaisa animated: palkein, sochna, laptop typing, bolna, celebrate — asal kaam ke status ke saath.
- 3 channel profiles dashboard, har channel ka style/voice/schedule/privacy.
- YouTube auto-upload: pehle docs/YOUTUBE-SETUP-Roman-Urdu.md parh kar apna Google Cloud OAuth Client ID/Secret Settings mein dalen (Muse ko na bhejen), har channel Connect karein. Video private upload hoti hai, check karke public karein. Free quota ~6 uploads/day.
- Pinkio auto-import: Settings mein Pinkio export folder dalen, nayi voiceover khud attach, saath wali same-name .txt script bhar degi.
