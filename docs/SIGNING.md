# Подпись установщиков

Сертификат не куплен и в этот репозиторий не кладётся. Пока секретов нет, сборка выпускает неподписанные файлы. Шаг сборки передаёт переменные в Tauri только если они непустые.

## Apple

Нужно членство Apple Developer Program: подпись приложения и нотаризация Mac входят в него. На странице записи указана цена **99 долларов США за год членства**. В других регионах сумма показывается в местной валюте при оплате. Бесплатная регистрация разработчика нотаризацию не даёт.

Оформить: [запись в Apple Developer Program](https://developer.apple.com/programs/enroll/). Сравнение возможностей, включая нотаризацию Mac: [обзор аккаунта](https://developer.apple.com/support/compare-memberships/).

Секреты сборки, когда членство уже есть: `APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID`. Это сертификат, пароль к нему, имя подписи и данные нотаризации. Их вводит человек в секретах GitHub, не в коде.

## Windows

Официальная служба Microsoft называется Artifact Signing (раньше Trusted Signing). По [описанию тарифов](https://learn.microsoft.com/en-us/azure/artifact-signing/how-to-change-sku) базовый тариф — **9,99 доллара США за учётную запись в месяц**, до 5 000 подписей, дальше 0,005 доллара за подпись. Расширенный тариф — 99,99 доллара в месяц и до 100 000 подписей. Та же цена названа на [странице продукта](https://azure.microsoft.com/en-us/products/artifact-signing). Отдельной цены за проверку личности на этих страницах нет: проверка входит в службу.

Публичное доверие для человека доступно только в США и Канаде. Для организации список стран шире, России в нём нет. Ограничение стран не относится к частному доверию. Подробности: [быстрый старт Artifact Signing](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart).

Секреты сборки для обычного сертификата в файле: `WINDOWS_CERTIFICATE` и `WINDOWS_CERTIFICATE_PASSWORD`. Пока их нет, установщик Windows не подписывается.

## Если ты в России

Публичное доверие Microsoft Artifact Signing человеку из России не подходит: на странице быстрого старта человек допускается только из США и Канады, а Россия не входит в список стран для организации. Ниже другие официальные варианты. Ничего из этого не куплено.

**Certum, сертификат для open source.** В магазине Certum три позиции для открытого кода: код за **25 евро**, облако SimplySign за **49 евро**, набор с картой и считывателем за **69 евро**. Облачный вариант хранит ключ в облачном HSM SimplySign, без своей флешки: [Open Source Code Signing in the Cloud](https://shop.certum.eu/open-source-code-signing-on-simplysign.html). В сертификате пишется имя человека с приставкой «Open Source Developer». Список документов: [какие документы нужны](https://support.certum.eu/en/code-signing-required-documents/). На этих страницах нет отдельной строки «выдаём в Россию» или «не выдаём в Россию». Перед оплатой это нужно спросить у Certum.

**Sectigo.** На [официальной странице](https://www.sectigo.com/ssl-certificates-tls/code-signing) есть OV, EV и выпуск на свой HSM (Luna, YubiKey, Google Cloud KMS, Fortanix, YubiHSM 2, nShield). В вопросах о цене написано: сертификат подписи кода начинается от **536,25 доллара США в год**, если взять вариант на пять лет; короче срок и EV стоят дороже. В проверке личности названы и организация, и человек. Про Россию на странице ничего нет.

**SSL.com.** На страницах заказа год стоит так: [OV](https://www.ssl.com/products/software-integrity/code-signing/ov/) — **129 долларов**, [EV для организации](https://www.ssl.com/products/software-integrity/code-signing/ev/) — **349 долларов**, [EV для ИП и человека без фирмы](https://www.ssl.com/products/software-integrity/code-signing/ev-sole-proprietor/) — **359 долларов**. Облачная подпись eSigner на [странице службы](https://www.ssl.com/products/software-integrity/signing-service/) начинается с **15 долларов в месяц** за 240 подписей, сертификат IV или OV там указан по **129 долларов в год**, EV — по 349. Свой облачный HSM у них с отдельной платой за проверку ключа: на страницах OV и EV это 1 275 долларов для AWS, 75 для Google и 75 для Azure. Про Россию на этих страницах ничего нет.
