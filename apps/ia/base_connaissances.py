"""
Contenu of départ of the database of connaissances (installé by the migration 0002).

each Response décrit a règle réellement appliquée by the platform. the administrateurs
the complètent ensuite depuis « assistant IA » : this file n'is more relu after l'installation.
"""

# (catégorie, question, Response, question en arabe, Response en arabe, keywords)
ENTREES = [
    ("COMPTE", "J'ai oublié mon mot de passe, que faire ?",
     "Sur la page de connexion, cliquez sur « Mot de passe oublié ? » et indiquez votre email universitaire : vous recevrez "
     "un lien pour en choisir un nouveau. Si aucun email n'arrive, contactez l'administrateur de la plateforme.",
     "نسيت كلمة المرور، ماذا أفعل؟",
     "في صفحة تسجيل الدخول، اضغط على «نسيت كلمة المرور؟» وأدخل بريدك الجامعي: ستصلك رسالة تحتوي على رابط لاختيار كلمة مرور "
     "جديدة. إذا لم تصلك الرسالة، تواصل مع مسؤول المنصة.",
     "connexion, login, accès, réinitialiser, compte bloqué, mdp, forgot password, change password, changer mot de passe, الدخول"),
    ("COMPTE", "Comment changer la langue ou le thème sombre ?",
     "La barre du haut permet de choisir entre français et arabe, et entre thème clair, sombre ou celui de l'appareil. Sur "
     "téléphone, le thème se trouve dans le menu du compte.",
     "كيف أغير اللغة أو المظهر الداكن؟",
     "من الشريط العلوي يمكنك الاختيار بين الفرنسية والعربية، وبين المظهر الفاتح أو الداكن أو مظهر الجهاز. على الهاتف، تجد المظهر "
     "في قائمة الحساب.",
     "arabe, français, dark mode, mode nuit, affichage"),
    ("COMPTE", "Quels formats de fichiers puis-je déposer ?",
     "PDF, Word, PowerPoint, Excel, OpenDocument et images, jusqu'à {taille_max_fichier_mo} Mo par fichier. Le rapport final "
     "doit être un PDF contenant du vrai texte, pas des pages scannées, pour pouvoir être archivé.",
     "ما هي صيغ الملفات المقبولة؟",
     "PDF وWord وPowerPoint وExcel وOpenDocument والصور، بحجم أقصى {taille_max_fichier_mo} ميغابايت لكل ملف. يجب أن يكون التقرير "
     "النهائي ملف PDF يحتوي على نص حقيقي وليس صفحات ممسوحة ضوئيا، حتى يمكن أرشفته.",
     "taille maximale, pdf, word, upload, déposer un document, format du rapport, fichier trop volumineux"),

    ("BINOME", "Comment former un groupe ?",
     "Ouvrez « Mon groupe » pendant la campagne, choisissez votre parcours (classique ou Startup) puis invitez des camarades de "
     "votre filière. Chacun rejoint le groupe quand il accepte. Nombre d'étudiants par groupe : {taille_classique} en PFE "
     "classique, {taille_startup} en PFE Startup.",
     "كيف أشكل فريقا؟",
     "افتح صفحة «فريقي» خلال فترة الحملة، واختر مسارك (كلاسيكي أو مؤسسة ناشئة)، ثم ادع زملاء من نفس شعبتك. ينضم كل زميل إلى "
     "الفريق عندما يقبل الدعوة. عدد الطلبة في الفريق: \u2066{taille_classique}\u2069 في المشروع الكلاسيكي، و\u2066{taille_startup}\u2069 "
     "في مشروع المؤسسة الناشئة.",
     "binôme, partenaire, camarade, inviter, invitation, faire un binôme, former un binôme, travailler seul, être seul, "
     "monôme, combien d'étudiants par projet, nombre maximal d'étudiants, ثنائي"),
    ("BINOME", "Puis-je faire un groupe avec un étudiant d'une autre filière ?",
     "Non. Tous les membres d'un groupe doivent être inscrits dans la même filière.",
     "هل يمكنني تشكيل فريق مع طالب من شعبة أخرى؟",
     "لا. يجب أن يكون جميع أعضاء الفريق مسجلين في نفس الشعبة.",
     "binôme, autre spécialité, département"),
    ("BINOME", "Puis-je changer ou quitter mon groupe ?",
     "Oui, tant que vous n'avez pas de projet. Pour changer, acceptez l'invitation d'un autre groupe de votre filière : vous "
     "quittez alors l'ancien et ses membres sont prévenus. Pour partir sans rejoindre un autre groupe, retirez d'abord vos "
     "candidatures en cours, puis utilisez « Quitter le groupe ». Dans le parcours classique, un groupe qui a classé ses vœux "
     "ne change plus entre la clôture de la campagne et les résultats.",
     "هل يمكنني تغيير الفريق أو مغادرته؟",
     "نعم، ما دام ليس لديك مشروع. لتغيير الفريق، اقبل دعوة فريق آخر من شعبتك: ستغادر فريقك القديم ويُبلَّغ أعضاؤه. وللمغادرة "
     "دون الانضمام إلى فريق آخر، اسحبوا أولا ترشحاتكم الجارية ثم استعمل «مغادرة الفريق». في المسار الكلاسيكي، لا يتغير الفريق "
     "الذي رتّب رغباته بين إغلاق الحملة وإعلان النتائج.",
     "binôme, séparer, changer de partenaire"),
    ("BINOME", "Peut-on ajouter un étudiant à un projet déjà accepté ?",
     "Oui, tant que le groupe n'a pas atteint le nombre maximal d'étudiants et que la soutenance n'est pas en préparation. "
     "Un membre invite un camarade depuis « Mon groupe » ; quand le camarade a dit oui, l'encadrant l'accepte ou le refuse. "
     "L'encadrant peut aussi ajouter lui-même un étudiant depuis la page du projet.",
     "هل يمكن إضافة طالب إلى مشروع تم قبوله؟",
     "نعم، ما دام الفريق لم يبلغ العدد الأقصى من الطلبة ولم يبدأ التحضير للمناقشة. يدعو أحد الأعضاء زميلا من صفحة «فريقي»، "
     "وبعد موافقة الزميل يقبله الأستاذ المشرف أو يرفضه. ويمكن للأستاذ المشرف أيضا أن يضيف طالبا بنفسه من صفحة المشروع.",
     "ajouter un membre, nouvel étudiant, rejoindre un projet, place libre, groupe incomplet, projet en cours"),
    ("BINOME", "Puis-je suivre le parcours classique et le parcours Startup la même année ?",
     "Non. Un étudiant suit un seul parcours PFE par année universitaire : classique ou Startup.",
     "هل يمكنني الجمع بين المسار الكلاسيكي ومسار المؤسسات الناشئة في نفس السنة؟",
     "لا. يتبع الطالب مسارا واحدا فقط لمشروع التخرج في السنة الجامعية: كلاسيكي أو مؤسسة ناشئة.",
     "deux parcours, choisir, différence"),

    ("CLASSIQUE", "Comment classer mes vœux ?",
     "Dans « Mes vœux », ajoutez jusqu'à {nb_max_voeux} sujets de votre filière et placez-les par ordre de préférence. Vous pouvez "
     "modifier la liste jusqu'à la clôture de la campagne.",
     "كيف أرتب رغباتي؟",
     "في صفحة «رغباتي»، أضف حتى {nb_max_voeux} مواضيع من شعبتك ورتبها حسب الأفضلية. يمكنك تعديل القائمة إلى غاية إغلاق الحملة.",
     "choix, préférence, liste, nombre de vœux, vœux max, vœux maximum, ordre"),
    ("CLASSIQUE", "Comment les sujets classiques sont-ils attribués ?",
     "Par ordre de mérite. Après la clôture, les groupes sont classés selon la moyenne de leurs membres, et chacun reçoit le "
     "premier de ses vœux encore disponible. Le responsable de filière vérifie puis publie les résultats.",
     "كيف يتم إسناد المواضيع الكلاسيكية؟",
     "حسب الاستحقاق. بعد إغلاق الحملة، تُرتب الفرق حسب معدل أعضائها، ويحصل كل فريق على أول رغبة لا تزال متاحة. يتحقق مسؤول "
     "التخصص من النتائج ثم ينشرها.",
     "affectation par mérite, affecter un sujet, sujets affectés, moyenne, classement des groupes, résultat d'affectation"),
    ("CLASSIQUE", "Comment déposer un recours ?",
     "Après la publication des affectations, ouvrez « Mes vœux » et expliquez votre motif. Vous avez {delai_recours_jours} jours, "
     "et un groupe ne peut déposer qu'un seul recours par campagne. Le responsable de filière vous répond sur la plateforme.",
     "كيف أقدم طعنا؟",
     "بعد نشر نتائج الإسناد، افتح صفحة «رغباتي» واشرح سبب الطعن. لديك {delai_recours_jours} أيام، ولا يمكن للفريق تقديم أكثر من "
     "طعن واحد في كل حملة. يرد عليك مسؤول التخصص عبر المنصة.",
     "contester, réclamation, pas d'accord, délai de recours, تظلم, احتجاج"),

    ("STARTUP", "Comment proposer une idée de Startup ?",
     "Dans « Mes candidatures », choisissez « Proposer une idée » : titre, description, objectifs, technologies, et jusqu'à trois "
     "encadrants classés. Si le premier refuse, l'idée passe automatiquement au suivant. Vous pouvez joindre votre business plan "
     "et votre BMC.",
     "كيف أقترح فكرة مؤسسة ناشئة؟",
     "في صفحة «ترشحاتي»، اختر «اقتراح فكرة»: العنوان والوصف والأهداف والتقنيات، وحتى ثلاثة مشرفين مرتبين. إذا رفض الأول، تنتقل "
     "الفكرة تلقائيا إلى التالي. يمكنك إرفاق مخطط الأعمال وBMC.",
     "innovation, entreprise, projet innovant, encadrant, soumettre"),
    ("STARTUP", "Comment postuler à un sujet Startup ?",
     "Dans « Sujets Startup », ouvrez un sujet de votre filière et rédigez votre motivation. L'enseignant accepte, refuse ou "
     "demande des modifications, et vous recevez une notification.",
     "كيف أترشح لموضوع مؤسسة ناشئة؟",
     "في صفحة «مواضيع المؤسسات الناشئة»، افتح موضوعا من شعبتك واكتب رسالة التحفيز. يقبل الأستاذ الترشح أو يرفضه أو يطلب تعديلات، "
     "ويصلك إشعار بذلك.",
     "candidature, motivation, candidater"),
    ("STARTUP", "À quoi servent le business plan, le BMC et l'avis de l'incubateur ?",
     "L'incubateur lit votre business plan (BP) et votre business model canvas (BMC), puis donne un avis : favorable, à corriger "
     "ou défavorable. Cet avis aide l'encadrant, qui garde la décision. Le jour de la soutenance, l'incubateur note le BP et le BMC : "
     "cette note compte pour {poids_note_bp_bmc} % de la note finale.",
     "ما فائدة مخطط الأعمال وBMC ورأي الحاضنة؟",
     "تقرأ الحاضنة مخطط الأعمال (BP) ونموذج الأعمال (BMC) ثم تعطي رأيا: موافق أو يحتاج تصحيحا أو غير موافق. يساعد هذا الرأي المشرف "
     "الذي يبقى صاحب القرار. يوم المناقشة، تقيّم الحاضنة BP وBMC، وتمثل هذه العلامة {poids_note_bp_bmc} % من العلامة النهائية.",
     "bp, incubateur, avis favorable, note bp bmc, الحاضنة"),

    ("STAGE", "Comment demander un stage ?",
     "Répondez à une offre dans « Offres de stage », ou créez une demande spontanée dans « Mes stages » en indiquant l'entreprise, "
     "le sujet et les dates. Un stage dure au plus {duree_max_stage_semaines} semaines et ne peut pas commencer dans le passé.",
     "كيف أطلب تربصا؟",
     "أجب على عرض في صفحة «عروض التربص»، أو أنشئ طلبا تلقائيا في صفحة «تربصاتي» مع ذكر المؤسسة والموضوع والتواريخ. لا تتجاوز مدة "
     "التربص {duree_max_stage_semaines} أسبوعا، ولا يمكن أن يبدأ في تاريخ سابق.",
     "entreprise, offre, demande spontanée, durée du stage, durée maximale, trouver un stage"),
    ("STAGE", "Peut-on faire un stage à plusieurs ?",
     "Nombre d'étudiants autorisé par stage : {taille_stage}. Pour un stage à plusieurs, choisissez vos camarades de la même "
     "filière dans la demande : elle part à l'entreprise quand tous ont donné leur accord. Chacun garde sa convention, son "
     "rapport et son attestation.",
     "هل يمكن إجراء التربص ضمن فريق؟",
     "عدد الطلبة المسموح به في كل تربص: \u2066{taille_stage}\u2069. للتربص مع زملاء، اخترهم من نفس شعبتك عند تقديم الطلب: يُرسل الطلب إلى "
     "المؤسسة بعد موافقة الجميع. ولكل طالب اتفاقيته وتقريره وشهادته.",
     "stage en groupe, stage en binôme, avec un camarade, combien d'étudiants par stage, تربص جماعي"),
    ("STAGE", "Comment obtenir ma convention de stage ?",
     "Une fois votre demande acceptée par l'entreprise, le responsable des stages établit la convention. Elle est signée par la "
     "faculté, puis par l'entreprise. Vous suivez chaque étape et téléchargez le document dans « Mes stages ».",
     "كيف أحصل على اتفاقية التربص؟",
     "بعد قبول المؤسسة لطلبك، يُعدّ مسؤول التربصات الاتفاقية. توقعها الكلية ثم المؤسسة. يمكنك متابعة كل مرحلة وتحميل الوثيقة من "
     "صفحة «تربصاتي».",
     "qui signe la convention, signature, vice-doyen, document, papier, convention signée"),
    ("STAGE", "Comment obtenir mon attestation de stage ?",
     "Déposez votre rapport dans « Mes stages ». Quand l'encadrant l'a validé, le responsable des stages établit l'attestation : "
     "elle est signée par l'entreprise, visée par le vice-doyen, puis signée par le doyen.",
     "كيف أحصل على شهادة التربص؟",
     "أودع تقريرك في صفحة «تربصاتي». بعد مصادقة المشرف عليه، يُعدّ مسؤول التربصات الشهادة: توقعها المؤسسة، ويؤشر عليها نائب العميد، ثم "
     "يوقعها العميد.",
     "fin de stage, rapport de stage, certificat"),
    ("STAGE", "Ai-je droit à une indemnité de stage ?",
     "L'indemnisation concerne les étudiants de L3 et de M2 dont la convention est signée. Joignez votre RIB et l'attestation de "
     "présence de l'entreprise dans « Mes stages », puis déposez le dossier : il est vérifié, transmis à la comptabilité et payé.",
     "هل يحق لي الحصول على منحة التربص؟",
     "تخص المنحة طلبة السنة الثالثة ليسانس والسنة الثانية ماستر الذين وُقّعت اتفاقيتهم. أرفق كشف الهوية البنكية (RIB) وشهادة الحضور من "
     "المؤسسة في صفحة «تربصاتي»، ثم أودع الملف: يتم التحقق منه ثم يُحال إلى المحاسبة للدفع.",
     "argent, stage payé, paiement du stage, rémunération, salaire, prime, rib, indemnisation, تعويض, المال"),

    ("SUIVI", "Comment déposer un livrable ?",
     "Ouvrez « Mon projet », choisissez le livrable et déposez votre fichier. Chaque dépôt crée une nouvelle version. Votre "
     "encadrant la valide ou demande des corrections ; un livrable validé ne peut plus être modifié.",
     "كيف أودع عملا مطلوبا؟",
     "افتح صفحة «مشروعي»، واختر العمل المطلوب ثم أودع ملفك. كل إيداع ينشئ نسخة جديدة. يصادق المشرف عليها أو يطلب تصحيحات، ولا يمكن "
     "تعديل عمل تمت المصادقة عليه.",
     "rapport, version, cahier des charges, envoyer, remise, الإيداع, التقرير"),
    ("SUIVI", "À quoi sert le journal de bord ?",
     "Vous y notez régulièrement le travail réalisé et les difficultés rencontrées. Votre encadrant le consulte, et vous pouvez "
     "l'exporter en PDF. Une à deux entrées par semaine suffisent.",
     "ما فائدة سجل المتابعة؟",
     "تسجل فيه بانتظام العمل المنجز والصعوبات. يطلع عليه المشرف، ويمكنك تصديره بصيغة PDF. يكفي إدخال أو إدخالان في الأسبوع.",
     "journal, cahier, activité hebdomadaire"),
    ("SUIVI", "Comment demander une rencontre à mon encadrant ?",
     "Dans « Mon projet », onglet Rencontres, proposez une date, un lieu ou un lien, et un ordre du jour. Votre encadrant confirme "
     "ou propose un autre moment. Vous pouvez aussi lui écrire depuis la messagerie.",
     "كيف أطلب لقاء مع المشرف؟",
     "في صفحة «مشروعي»، تبويب اللقاءات، اقترح تاريخا ومكانا أو رابطا وجدول أعمال. يؤكد المشرف الموعد أو يقترح وقتا آخر. يمكنك أيضا "
     "مراسلته عبر المراسلة.",
     "rendez-vous, réunion, contacter l'encadrant, voir mon encadrant"),
    ("SUIVI", "Quand mon projet est-il signalé en retard ?",
     "Quand un livrable a dépassé son échéance, ou après {jours_inactivite_retard} jours sans aucune activité sur le projet. Vous et "
     "votre encadrant êtes prévenus. Déposez le livrable attendu pour revenir à la normale.",
     "متى يُعتبر مشروعي متأخرا؟",
     "عندما يتجاوز عمل مطلوب أجله، أو بعد {jours_inactivite_retard} يوما دون أي نشاط في المشروع. يصلك إشعار أنت ومشرفك. أودع العمل "
     "المطلوب للعودة إلى الوضع العادي.",
     "retard, échéance dépassée, inactivité, avertissement"),

    ("SOUTENANCE", "Comment se déroule la soutenance ?",
     "Présentez-vous en groupe quinze minutes avant l'heure indiquée dans « Ma soutenance ». Vous exposez votre travail devant le jury, "
     "puis vous répondez aux questions. Chaque membre du jury note selon une grille commune, et le jury délibère.",
     "كيف تجري المناقشة؟",
     "احضرا قبل الموعد المبين في صفحة «مناقشتي» بخمس عشرة دقيقة. تعرضان عملكما أمام اللجنة ثم تجيبان على الأسئلة. يقيّم كل عضو في "
     "اللجنة وفق شبكة موحدة، ثم تتداول اللجنة.",
     "présentation, jury, oral, déroulement, durée de la soutenance"),
    ("SOUTENANCE", "Quand verrai-je ma note de soutenance ?",
     "Après la délibération, le chef de département publie les résultats. Votre note et votre mention apparaissent alors dans "
     "« Ma soutenance », et vous recevez une notification.",
     "متى أرى علامة المناقشة؟",
     "بعد المداولات، ينشر رئيس القسم النتائج. تظهر عندها علامتك وتقديرك في صفحة «مناقشتي»، ويصلك إشعار.",
     "voir ma note, résultat de soutenance, mention, publication des notes, délibération, النقطة, النتيجة"),
    ("SOUTENANCE", "Le jury a demandé des corrections, que faire ?",
     "Déposez le rapport corrigé dans « Mon projet », sur le livrable du rapport final, avant la date limite indiquée dans "
     "« Ma soutenance ». Votre encadrant le valide, puis la bibliothèque l'archive.",
     "طلبت اللجنة تصحيحات، ماذا أفعل؟",
     "أودع التقرير المصحح في صفحة «مشروعي»، ضمن التقرير النهائي، قبل الأجل المبين في صفحة «مناقشتي». يصادق عليه المشرف ثم تؤرشفه "
     "المكتبة.",
     "rapport corrigé, correction après soutenance, mémoire final"),
    ("SOUTENANCE", "Que se passe-t-il si je suis absent le jour de la soutenance ?",
     "Le jury constate l'absence et la soutenance n'a pas lieu. Un nouveau créneau peut être fixé : contactez rapidement votre "
     "responsable de filière avec un justificatif.",
     "ماذا يحدث إذا تغيبت يوم المناقشة؟",
     "تعاين اللجنة الغياب ولا تجري المناقشة. يمكن تحديد موعد جديد: تواصل بسرعة مع مسؤول التخصص وقدم مبررا.",
     "absence, malade, maladie, reporter la soutenance, empêchement, retard à la soutenance, غياب, مرض"),
]


def installer(modele):
    """Crée the entrées if the database is empty. `modele` : EntreeBaseConnaissances (version of the migration)."""
    if modele.objects.exists():
        return 0
    modele.objects.bulk_create([
        modele(categorie=c, question=q, reponse=r, question_ar=qa, reponse_ar=ra, mots_cles=m)
        for c, q, r, qa, ra, m in ENTREES
    ])
    return len(ENTREES)
