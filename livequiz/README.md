# Lokale livequiz

Deze zelfstandige toevoeging werkt met **alle 26 vragen** uit `quiz.html`.
De bestaande quizbestanden zijn niet aangepast voor de livequiz en blijven
zonder server werken.

## Starten

1. Verbind de laptop en de telefoons met hetzelfde wifi-netwerk.
2. Open in Finder de map `livequiz` en dubbelklik op **Start livequiz.command**.
   De quiz opent automatisch in je browser. Laat het terminalvenster dat opent
   tijdens de quiz staan.
3. Laat je vrienden de **QR-code op de eerste slide** scannen en hun naam
   invullen. De deelnemerslink staat ook in het menu **LIVE**.
   Deel de presentatorlink uit je browser niet: die geeft toegang tot de bediening.
4. Gebruik de pijltjestoetsen of scroll zoals gewoonlijk. De telefoons volgen
   de slide.
5. Druk bij een vraag op het pijltje naar de volgende slide: de vraag sluit
   en de tussenstand of de beoordelingsslide verschijnt.
   Meerkeuzevragen, schuifjes, de maandkeuze en volgordevragen worden automatisch nagekeken.
   Bij de open vragen 11, 19, 23 en 25 geef je per antwoord **Goed** of **Fout** aan en klik je
   op **Toon tussenstand** of druk je op het pijltje naar rechts. Deelnemers
   zien daarna hun eigen uitslag. Gebruik opnieuw het pijltje om verder te gaan.
   Met het pijltje terug ga je van de tussenstand terug naar de vraag.
6. Na de tussenstand van vraag 26 brengt het volgende pijltje je naar de
   eindranglijst. Bij gelijke scores delen deelnemers hun plaats en kunnen
   er meerdere winnaars zijn. Met het pijltje terug keer je naar vraag 26.
   Zijn eerdere open antwoorden nog niet beoordeeld, dan is de eindstand
   voorlopig totdat je die vragen alsnog nakijkt.

Antwoorden worden automatisch opgeslagen en kunnen worden gewijzigd zolang de
vraag open is; er is geen verzendknop. Ook de getoonde beginstand van een
schuifje of volgorde wordt opgeslagen. Vraag als quizmaster of iedereen klaar
is voordat je doorgaat. Bij het afsluiten, ook door scrollen, wacht de quiz
maximaal vier seconden op bevestiging van de telefoons. Krijgt een telefoon
geen verbinding, dan zie je een waarschuwing met de naam; alleen het laatst
opgeslagen antwoord kan worden gebruikt. Controleer de verbinding en open de
vraag eventueel opnieuw.

Bij teruggaan wachten deelnemers die al een latere vraag hebben gezien. Keer
naar een eerdere vraag terug om de uitslag te bekijken of open antwoorden
alsnog te beoordelen. Moeten deelnemers opnieuw kunnen antwoorden, gebruik dan
op de uitslag- of beoordelingsslide **Vraag opnieuw openen**. Ingestuurde
antwoorden blijven behouden; beoordelingen en punten voor die vraag worden
opnieuw bepaald.

Bij vragen 8 en 26 slepen deelnemers de letters naar de juiste volgorde;
de pijltjes naast de letters werken ook. Elke juiste positie levert één punt
op, plus twee extra punten als alle vijf goed zijn: maximaal zeven punten per
vraag. Sleepvragen geven geen tijdpunten. Bij vraag 8 zijn A en B op positie
3 en 4 allebei goed. Bij vraag 23 vullen deelnemers een heel
getal in zonder punten of komma's.

Bij alle andere vragen levert een goed antwoord één punt op, plus tijdpunten
op basis van het aantal goede antwoorden. Zijn er bijvoorbeeld drie goede
antwoorden, dan krijgen die deelnemers respectievelijk twee, één en nul
tijdpunten, van snel naar langzaam. De laatste wijziging telt; een ongewijzigd
antwoord opnieuw opslaan verandert de tijd niet. Bij een exact gelijke
registratietijd krijgen deelnemers evenveel tijdpunten: één voor ieder goed
antwoord dat later is geregistreerd. De server registreert de tijd bij ontvangst,
dus de netwerkverbinding kan invloed hebben. Open antwoorden krijgen hun
tijdpunten na de beoordeling.

Deelnemers kunnen hun pagina verversen of even de verbinding verliezen; hun
sessie blijft in dezelfde browser bewaard zolang de server draait. Namen,
antwoorden en scores staan alleen in het geheugen. Open na afloop **LIVE** en
klik op **Quiz stoppen**; dan verdwijnen ze. Na een herstart is er een nieuwe
presentatorlink en moeten deelnemers zich opnieuw aanmelden. Je kunt het
terminalvenster dan sluiten.

## Problemen oplossen

- Controleer of alle apparaten op dezelfde wifi zitten. Een gastnetwerk kan
  onderlinge verbindingen blokkeren. De macOS-firewall kan vragen of Python
  inkomende verbindingen mag ontvangen.
- Verbind de laptop vóór het starten met wifi. Wissel je van netwerk, stop dan
  de quiz en start opnieuw voor een nieuwe QR-code.
- Is de deelnemerslink verkeerd, zoek dan het lokale IPv4-adres van de laptop
  op in de wifi-instellingen. Als alternatief kun je in Terminal starten met
  `python3 livequiz/server.py --address 192.168.1.10` (gebruik je eigen adres).
- Lukt het openen niet, klik in Finder met de rechtermuisknop op het startbestand
  en kies **Open**. Controleer of Python 3 op de Mac beschikbaar is.
- Vraagteksten en opties worden bij het starten uit `quiz.html` gelezen.
  Herstart de server nadat je deze hebt gewijzigd. De juiste antwoorden voor
  meerkeuzevragen zijn gekoppeld aan de volgorde van de opties; controleer die
  als je opties wijzigt.
- Bestaande externe afbeeldingen en lettertypen hebben nog steeds internet
  nodig, net als in de oorspronkelijke quiz.

Gebruik dit op een vertrouwd lokaal netwerk, niet als publiek toegankelijke
internetdienst. De presentatorbediening is alleen beschikbaar op de laptop
zelf en vereist de geheime presentatorlink.

## Verwijderen

Stop de server en verwijder de map `livequiz`. De oorspronkelijke quiz is
dan weer precies zoals zonder deze toevoeging. Deelnemers kunnen hun bewaarde
sessie verwijderen door hun browsergegevens voor de deelnemerslink te wissen.
