/**
 * Zentrale Stelle für den Haftungs-/Nutzungshinweis.
 *
 * Wenn sich der Text inhaltlich ändert, LEGAL_VERSION erhöhen. Beim nächsten
 * Start erscheint der Dialog dann erneut. Der gleiche Text liegt für die
 * Tester-Pakete unter docs/release/HINWEISE-HAFTUNG.md.
 */

export const LEGAL_VERSION = '1.1'

export const LEGAL_TITLE = 'Hinweise & Haftung'

export const LEGAL_INTRO =
  'SolarSicht ist ein privates Hilfsprogramm. Es soll dir beim Planen und '
  + 'Beurteilen deiner PV-Anlage helfen – ersetzt aber keine fachliche Planung.'

export const LEGAL_SECTIONS = [
  {
    title: 'Ohne Gewähr',
    paragraphs: [
      'Alle Prognosen und Berechnungen in SolarSicht sind Schätzungen. Das gilt '
      + 'insbesondere für die String-, Spannungs- und Stromprüfung, für die '
      + 'Vorlagenwerte aus Datenblättern, für die Verschattungsberechnung und für '
      + 'den Planer. Sie können falsch sein, weil Annahmen, Datenblattwerte, '
      + 'Wetterdaten oder Geometrien nicht zu deiner Anlage passen.',
      'SolarSicht ersetzt weder das Datenblatt noch die Planung und Abnahme durch '
      + 'eine Elektrofachkraft. Hersteller-Datenblatt und Montageanleitung haben '
      + 'immer Vorrang vor den Werten und Hinweisen in dieser App.',
    ],
  },
  {
    title: 'Arbeiten an der DC-Seite sind lebensgefährlich',
    paragraphs: [
      'An der Gleichspannungsseite können je nach Verschaltung deutlich über '
      + '1000 V anliegen. Ein Fehler kann dich oder andere Menschen schwer '
      + 'verletzen oder töten. Arbeiten an der DC-Seite dürfen nur von einer '
      + 'Elektrofachkraft ausgeführt werden – auch das Stecken, Umstecken oder '
      + 'Messen an Modulstrings.',
      'Schalte die Anlage vor Arbeiten nach den Vorgaben des Herstellers frei und '
      + 'prüfe die Spannungsfreiheit. Verlasse dich dabei nie allein auf diese App.',
    ],
  },
  {
    title: 'Keine Haftung',
    paragraphs: [
      'Soweit gesetzlich zulässig, wird keine Haftung für Schäden an '
      + 'Wechselrichtern, Modulen, Gebäuden oder anderen Sachen sowie für '
      + 'Ertragsausfälle übernommen. Das gilt auch für Schäden, die daraus '
      + 'entstehen, dass du dich auf Prognosen, Vorlagenwerte oder Prüfergebnisse '
      + 'dieser App verlässt.',
      'Ausgenommen sind Vorsatz und grobe Fahrlässigkeit sowie Personenschäden. '
      + 'Zwingende gesetzliche Haftung bleibt unberührt.',
    ],
  },
  {
    title: 'Datenquellen und Lizenzen',
    paragraphs: [
      'Kartendaten: © OpenStreetMap-Mitwirkende (ODbL). Wetterdaten der Prognose: '
      + 'Open-Meteo (CC BY 4.0). Luftbilder: basemap.at bzw. Esri und deren jeweilige '
      + 'Quellen. Die Nutzung erfolgt nach den Bedingungen der jeweiligen Anbieter.',
      'Planungswetter: Data and calculations based on PVGIS – © European Union, Joint '
      + 'Research Centre. Fallback: Open-Meteo-Archiv (CC BY 4.0). PV-Ertrag: pvlib '
      + '(BSD-3-Clause).',
      'Haushalts-, E-Auto- und Wärmepumpen-Lastprofile sind eigene synthetische Profile '
      + 'von SolarSicht. Es werden keine BDEW-, APCS- oder HTW-Profile (CC BY-NC) '
      + 'eingebettet. Förder- und Preisangaben stammen aus den in der App genannten '
      + 'Quellen und sind keine Zusage.',
    ],
  },
]

export const LEGAL_CONSENT_LABEL =
  'Ich habe verstanden, dass die Berechnungen ohne Gewähr sind.'
