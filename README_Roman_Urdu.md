# Oracle Mumbai 1 OCPU + 12 GB Auto-Creator (GitHub Actions)

Yeh starter pack **sirf VM automatically create karne ki koshish** karta hai. Har 30 minute ek short GitHub Action job chalti hai. Server milne par duplicate create nahi hota, aur optional Telegram notification aati hai. **Idle reclamation se bachne ki guarantee nahi deta.**

## Pehle Oracle par ye tayyar karein

1. Oracle Cloud Console > apni **home region** Mumbai (ap-mumbai-1) verify karein.
2. Compartment select karein. Ek **public regional subnet** banayein/janiye jahan public IP allowed ho, aur SSH inbound access ko apne IP tak restrict karein.
3. Compute > Create instance ke andar **VM.Standard.A1.Flex**, Ubuntu/Oracle Linux ka **Arm64 + Always Free-eligible image**, aur sahi availability domain note karein. Image OCID note karein. Storage **50 GB** rakhein; tenancy ka storage usage check karein.
4. Oracle Console > Profile / Identity > User settings > API keys > Add API key > Generate pair. **Private PEM** download karein, fingerprint + User OCID + Tenancy OCID note karein. Yeh **API signing private key** hai. **SSH public key se alag** hai.
5. Compute access ke liye normal **SSH keypair** banayein, public key `ssh-ed25519 ...` ya `ssh-rsa ...` string note karein. SSH private key safely apne paas rakhein, kabhi GitHub repository mein commit nahi karein.
6. OCI IAM mein API user ko sirf required compartment mein compute launch/list aur VNIC/volume related minimal permission dein. Default root/admin account ki unrestricted key use na karein.
7. Cost risk kam rakhne ke liye ek hi VM, **1 OCPU / 12 GB**, Always Free image, home region, aur available Always Free storage limits verify karein. Trial credits mein paid resources accidental create ho sakte hain.

## GitHub par files upload karein (mobile se bhi)

1. github.com par sign in karein, **New repository** banayein. Security ke liye **Private recommended**; public bhi ho sakti hai lekin credentials hamesha Secrets mein hon.
2. Iss ZIP ki files repository ke root mein bilkul isi structure se upload/create karein:

   - `auto_oracle.py`
   - `requirements.txt`
   - `.github/workflows/oracle-a1.yml`
   - `README_Roman_Urdu.md`

3. Repo > **Settings > Secrets and variables > Actions > New repository secret** par neeche wale secrets add karein:

| Secret | Kahan se milega |
|---|---|
| `OCI_TENANCY_OCID` | Oracle Tenancy details |
| `OCI_USER_OCID` | Oracle IAM user details |
| `OCI_FINGERPRINT` | Oracle API key settings |
| `OCI_PRIVATE_KEY` | API signing private PEM ka **poora text** (BEGIN se END tak) |
| `OCI_COMPARTMENT_OCID` | Compartment details |
| `OCI_AVAILABILITY_DOMAIN` | Compute create page e.g. `xxxx:AP-MUMBAI-1-AD-1` |
| `OCI_SUBNET_OCID` | Public subnet details |
| `OCI_IMAGE_OCID` | Official Always Free Arm64 image details |
| `OCI_SSH_PUBLIC_KEY` | Sirf SSH public key |
| `TELEGRAM_BOT_TOKEN` | Optional, Telegram BotFather se |
| `TELEGRAM_CHAT_ID` | Optional, jis chat mein alert lena hai |

**Important:** Kisi bhi secret ki value `.py`, `.yml`, README, GitHub issue/comment, ya public repository mein bilkul paste na karein.

## Start kaise karein

1. GitHub repo > **Actions** tab kholein.
2. `Oracle Mumbai A1 auto create` workflow select karein.
3. **Run workflow** click karein, branch `main` select karein, phir run karein.
4. Job ke logs mein dekhein: `Out of host capacity` ka matlab next schedule par retry, `VM create request accepted` ka matlab create request send ho gayi. Successful provisioning Oracle Console par `RUNNING` check karein.
5. Bina kuch kiye job **har 30 minute** chalti rahegi (exact time guarantee nahi). PC/mobile band ho sakta hai.
6. Server create ho jaaye to **Actions > workflow > ... > Disable workflow** kar dein (unnecessary checks aur future unintended recreation se bachne ke liye). Server ki ongoing monitoring alag system se configure karein.

## Server milne ke baad: asli monitoring (Phase 2)

- Oracle VM mein **n8n** ya apni actual service install karein aur usay systemd/Docker restart policy par chalayein.
- **Uptime Kuma** (alag host) ya doosre external health-check se service ka HTTPS endpoint monitor karein; Telegram/email alerts configure karein.
- OCI Monitoring metrics aur alarms se CPU, RAM (agent required ho sakta hai), network monitor karein.
- **n8n data aur database backups** server ke bahar rakhein. VM ko Oracle reclaim kare to service/volumes recover karne ka plan rakhein.
- Sirf ping ya artificial CPU load server ko reclaim na hone ki guarantee nahi deta; Oracle idle A1 instances ko 7-day utilization window par reclaim kar sakta hai.

## Mobile se

- Android/iPhone ke browser mein GitHub Desktop Site mode use kar sakte hain.
- GitHub website par repo files create/edit, **Settings > Secrets**, aur **Actions > Run workflow** use hota hai. GitHub par schedule chalne ke baad phone online rehna zaroori nahi.
- Oracle Console browser se details retrieve kar sakte hain. PEM download aur multiple-line secret mobile par sambhalna mushkil ho sakta hai; first setup PC par asaan hota hai.
- Termux (Android) par local Python bhi run ho sakta hai, lekin battery/network restrictions ke wajah se continuous monitoring ke liye GitHub Actions zyada suitable hai.

## Limitations

- Oracle ki capacity milne ki koi guarantee nahi. Scheduler delays/skip ho sakte hain.
- OCI username/key/permissions, subnet, image OCID, AD mismatches normal errors denge; in errors ko script hide nahi karegi.
- Agar same name ke instance kisi **dusre compartment** mein ho to yeh script use check nahi karti. Pehle account-wide resources verify karein.
- GitHub public repositories mein 60 days no activity par scheduled workflow automatically disabled ho sakta hai.
- GitHub public standard runners free hain; private repos included monthly quota use karti hain.
- Free Tier A1 allowance for Always Free account **2 OCPU and 12 GB RAM total** hai, separate free AMD micro resources bhi ho sakte hain. Extra trial usage paid/discontinued ho sakta hai.

Official documentation:
- https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- https://docs.oracle.com/en-us/iaas/Content/API/Concepts/apisigningkey.htm
- https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
- https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets
