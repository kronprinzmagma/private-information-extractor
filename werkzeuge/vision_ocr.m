// vision_ocr: Texterkennung mit Apple Vision fuer die Seitenbilder von lokal_aufbereiten.py (Plan 02-14).
//
// Dieses Programm soll ausserhalb der Sandbox laufen, also mit allen Rechten des Benutzers. Deshalb:
//   - keine Argumente, keine Umgebungsvariablen; der Bilderordner ist beim Bauen fest eingetragen;
//   - der Ordner wird Teil fuer Teil ohne symbolische Verknuepfungen geoeffnet;
//   - gelesen werden nur gewoehnliche Dateien «<64 Hex>-<Seite>.jpg» des eigenen Benutzers mit genau einem
//     Verweis und hoechstens 20 MB, ueber den geprueften Deskriptor;
//   - geschrieben wird nur «<gleicher Stamm>.vision.json» im selben Ordner, nie ueber Bestehendes (0600);
//   - es startet keine Programme, oeffnet keine Verbindungen und gibt nur Zahlen aus.
//
// Zulaessig sind genau zwei Ordner: `<Repo>/lokal/aufbereitet/seiten` (Testordner, Phase 02) und
// `<Repo>/lokal/ablage/<Wurzel-ID>/seiten` (Arbeitsbereich einer Ablage-Wurzel, Plan 03-02a; Wurzel-ID: 16 Zeichen
// 0-9/a-f). Je Wurzel ein eigenes Programm.
//
// Bauen (im Repo, mit dem eigenen absoluten Pfad; die Anfuehrungszeichen gehoeren dazu), je eine Zeile:
//   mkdir -p ~/bin
//   clang -fobjc-arc -O2 -framework Foundation -framework Vision -framework ImageIO -framework CoreGraphics
//     -DORDNER="\"$PWD/lokal/aufbereitet/seiten\"" -o ~/bin/vision_ocr werkzeuge/vision_ocr.m
//   clang -fobjc-arc -O2 -framework Foundation -framework Vision -framework ImageIO -framework CoreGraphics
//     -DORDNER="\"$PWD/lokal/ablage/<Wurzel-ID>/seiten\"" -o ~/bin/vision_ocr_ablage-<Wurzel-ID> werkzeuge/vision_ocr.m
// Die zweite Zeile mit eingesetzter Wurzel-ID gibt `python ablage_benennen.py vision-anleitung WURZEL` aus.
// Nach jeder Aenderung an dieser Datei: erst den Unterschied lesen, dann neu bauen.
//
// Eine leere .vision.json bedeutet: das Programm brach bei diesem Bild ab. Es wird nicht nochmals versucht.
//
// Ausstieg: 0 gut, 2 abgewiesen (Aufruf oder Ordner), 3 kein einziges der offenen Bilder erkannt.

#import <CoreGraphics/CoreGraphics.h>
#import <Foundation/Foundation.h>
#import <ImageIO/ImageIO.h>
#import <Vision/Vision.h>

#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#ifndef ORDNER
#error "Beim Bauen -DORDNER=\"/absoluter/pfad/lokal/aufbereitet/seiten\" angeben."
#endif

#define ENDE_AUFBEREITET "/lokal/aufbereitet/seiten"
#define TEIL_ABLAGE "/lokal/ablage/"
#define TEIL_SEITEN "/seiten"
#define KENNUNG_LAENGE 16
#define BILD_BYTES_MAX (20 * 1024 * 1024)
#define BILD_KANTE_MAX 12000

// Endet der Pfad auf `ende`?
static int endet_auf(const char *pfad, size_t laenge, const char *ende) {
    size_t n = strlen(ende);
    return laenge >= n && strcmp(pfad + laenge - n, ende) == 0;
}

// Endet der Pfad auf TEIL_ABLAGE + genau KENNUNG_LAENGE Zeichen 0-9/a-f + TEIL_SEITEN?
static int endet_auf_ablage(const char *pfad, size_t laenge) {
    size_t vorne = strlen(TEIL_ABLAGE), hinten = strlen(TEIL_SEITEN), gesamt = vorne + KENNUNG_LAENGE + hinten;
    if (laenge < gesamt || !endet_auf(pfad, laenge, TEIL_SEITEN)) {
        return 0;
    }
    const char *start = pfad + laenge - gesamt;
    if (strncmp(start, TEIL_ABLAGE, vorne) != 0) {
        return 0;
    }
    for (size_t i = 0; i < KENNUNG_LAENGE; i++) {
        char c = start[vorne + i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) {
            return 0;
        }
    }
    return 1;
}

// Der feste Ordner, Teil fuer Teil mit O_NOFOLLOW. -1, wenn etwas nicht stimmt.
static int oeffne_ordner(void) {
    const char *pfad = ORDNER;
    size_t laenge = strlen(pfad);
    if (pfad[0] != '/' || laenge >= 4096 ||
        !(endet_auf(pfad, laenge, ENDE_AUFBEREITET) || endet_auf_ablage(pfad, laenge))) {
        return -1;
    }
    char kopie[4096];
    memcpy(kopie, pfad, laenge + 1);
    int fd = open("/", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    char *rest = NULL;
    for (char *teil = strtok_r(kopie, "/", &rest); fd >= 0 && teil != NULL; teil = strtok_r(NULL, "/", &rest)) {
        if (strcmp(teil, ".") == 0 || strcmp(teil, "..") == 0) {
            close(fd);
            return -1;
        }
        int weiter = openat(fd, teil, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        close(fd);
        fd = weiter;
    }
    struct stat s;
    if (fd >= 0 && (fstat(fd, &s) != 0 || s.st_uid != getuid())) {
        close(fd);
        return -1;
    }
    return fd;
}

// «<64 Hex>-<1 bis 3 Ziffern>» vor der Endung: Laenge des Stamms, sonst 0.
static size_t stamm_laenge(const char *name, const char *endung) {
    size_t n = strlen(name), e = strlen(endung);
    if (n <= e || strcmp(name + n - e, endung) != 0) {
        return 0;
    }
    size_t stamm = n - e;
    if (stamm < 66 || stamm > 68 || name[64] != '-') {
        return 0;
    }
    for (size_t i = 0; i < stamm; i++) {
        char c = name[i];
        BOOL ziffer = c >= '0' && c <= '9';
        if (i < 64 ? !(ziffer || (c >= 'a' && c <= 'f')) : (i > 64 && !ziffer)) {
            return 0;
        }
    }
    return stamm;
}

// Liest das Bild ueber den geprueften Deskriptor; nil bei jedem Zweifel.
static NSData *lies_bild(int ordner, const char *name) {
    // O_NONBLOCK: eine benannte Pipe mit passendem Namen soll das Programm nicht anhalten.
    int fd = openat(ordner, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC);
    if (fd < 0) {
        return nil;
    }
    struct stat s;
    if (fstat(fd, &s) != 0 || !S_ISREG(s.st_mode) || s.st_nlink != 1 || s.st_uid != getuid() ||
        s.st_size < 3 || s.st_size > BILD_BYTES_MAX) {
        close(fd);
        return nil;
    }
    NSMutableData *daten = [NSMutableData dataWithLength:(NSUInteger)s.st_size];
    unsigned char *ziel = daten.mutableBytes;
    size_t gelesen = 0;
    while (gelesen < (size_t)s.st_size) {
        ssize_t n = read(fd, ziel + gelesen, (size_t)s.st_size - gelesen);
        if (n <= 0) {
            close(fd);
            return nil;
        }
        gelesen += (size_t)n;
    }
    close(fd);
    // Nur JPEG: ImageIO soll nichts anderes auslegen.
    if (ziel[0] != 0xFF || ziel[1] != 0xD8 || ziel[2] != 0xFF) {
        return nil;
    }
    return daten;
}

static NSArray *punkt(CGPoint p) {
    return @[ @(p.x), @(p.y) ];
}

// Je Wort der Zeile (durch Leerraum getrennt) Text und vier Ecken ueber `boundingBoxForRange` des Wortbereichs
// (03-05l, fuer die Textschicht im PDF). Ein Wort ohne Ecken wird uebergangen.
static NSArray *woerter_von(VNRecognizedText *text) {
    NSMutableArray *woerter = [NSMutableArray array];
    NSString *zeile = text.string;
    NSCharacterSet *leer = [NSCharacterSet whitespaceAndNewlineCharacterSet];
    NSUInteger i = 0, laenge = zeile.length;
    while (i < laenge) {
        while (i < laenge && [leer characterIsMember:[zeile characterAtIndex:i]]) {
            i++;
        }
        NSUInteger von = i;
        while (i < laenge && ![leer characterIsMember:[zeile characterAtIndex:i]]) {
            i++;
        }
        if (i == von) {
            break;
        }
        NSRange bereich = NSMakeRange(von, i - von);
        VNRectangleObservation *wort = [text boundingBoxForRange:bereich error:NULL];
        if (wort == nil) {
            continue;
        }
        [woerter addObject:@{
            @"text" : [zeile substringWithRange:bereich],
            @"ecken" : @[ punkt(wort.topLeft), punkt(wort.topRight), punkt(wort.bottomRight),
                          punkt(wort.bottomLeft) ],
        }];
    }
    return woerter;
}

// Das Ergebnis als JSON oder nil. Ecken: oben links, oben rechts, unten rechts, unten links; Anteile 0 bis 1,
// Ursprung unten links (wie Vision). Seit 03-05q zusaetzlich `blatt`: die vier Ecken des erkannten Dokuments
// (VNDetectDocumentSegmentationRequest, macOS 12) mit Konfidenz; fehlt, wenn Vision kein Blatt findet. Seit 03-05l
// je Zeile zusaetzlich `woerter` (siehe `woerter_von`).
static NSData *erkenne(NSData *daten, int seite) {
    NSDictionary *hinweis = @{(__bridge NSString *)kCGImageSourceTypeIdentifierHint : @"public.jpeg"};
    CGImageSourceRef quelle = CGImageSourceCreateWithData((__bridge CFDataRef)daten, (__bridge CFDictionaryRef)hinweis);
    if (quelle == NULL) {
        return nil;
    }
    CFStringRef art = CGImageSourceGetType(quelle);
    CGImageRef bild = NULL;
    if (art != NULL && CFStringCompare(art, CFSTR("public.jpeg"), 0) == kCFCompareEqualTo) {
        bild = CGImageSourceCreateImageAtIndex(quelle, 0, NULL);
    }
    CFRelease(quelle);
    if (bild == NULL) {
        return nil;
    }
    size_t breite = CGImageGetWidth(bild), hoehe = CGImageGetHeight(bild);
    if (breite == 0 || hoehe == 0 || breite > BILD_KANTE_MAX || hoehe > BILD_KANTE_MAX) {
        CGImageRelease(bild);
        return nil;
    }
    VNRecognizeTextRequest *auftrag = [[VNRecognizeTextRequest alloc] init];
    auftrag.recognitionLevel = VNRequestTextRecognitionLevelAccurate;
    auftrag.usesLanguageCorrection = YES;
    auftrag.recognitionLanguages = @[ @"de-DE", @"fr-FR", @"en-US", @"it-IT" ];
    NSMutableArray *auftraege = [NSMutableArray arrayWithObject:auftrag];
    VNDetectDocumentSegmentationRequest *blatt_auftrag = nil;
    if (@available(macOS 12.0, *)) {
        blatt_auftrag = [[VNDetectDocumentSegmentationRequest alloc] init];
        [auftraege addObject:blatt_auftrag];
    }
    VNImageRequestHandler *bearbeiter = [[VNImageRequestHandler alloc] initWithCGImage:bild options:@{}];
    NSError *fehler = nil;
    BOOL gut = [bearbeiter performRequests:auftraege error:&fehler];
    CGImageRelease(bild);
    if (!gut) {
        return nil;
    }
    NSMutableArray *zeilen = [NSMutableArray array];
    for (VNRecognizedTextObservation *fund in auftrag.results) {
        VNRecognizedText *text = [[fund topCandidates:1] firstObject];
        if (text == nil) {
            continue;
        }
        // Die Ecken des Textbereichs folgen der Leserichtung; daraus bestimmt das Modul die Drehung.
        VNRectangleObservation *kasten = [text boundingBoxForRange:NSMakeRange(0, text.string.length) error:NULL];
        if (kasten == nil) {
            kasten = fund;
        }
        [zeilen addObject:@{
            @"text" : text.string,
            @"konfidenz" : @(text.confidence),
            @"ecken" : @[ punkt(kasten.topLeft), punkt(kasten.topRight), punkt(kasten.bottomRight),
                          punkt(kasten.bottomLeft) ],
            @"woerter" : woerter_von(text),
        }];
    }
    NSMutableDictionary *ergebnis =
        [@{@"seite" : @(seite), @"breite" : @(breite), @"hoehe" : @(hoehe), @"zeilen" : zeilen} mutableCopy];
    VNRectangleObservation *blatt_fund = nil;
    for (VNRectangleObservation *fund in blatt_auftrag.results) {
        if (blatt_fund == nil || fund.confidence > blatt_fund.confidence) {
            blatt_fund = fund;
        }
    }
    if (blatt_fund != nil) {
        ergebnis[@"blatt"] = @{
            @"konfidenz" : @(blatt_fund.confidence),
            @"ecken" : @[ punkt(blatt_fund.topLeft), punkt(blatt_fund.topRight), punkt(blatt_fund.bottomRight),
                          punkt(blatt_fund.bottomLeft) ],
        };
    }
    return [NSJSONSerialization dataWithJSONObject:ergebnis options:0 error:NULL];
}

static BOOL schreibe_alles(int fd, NSData *daten) {
    const unsigned char *quelle = daten.bytes;
    size_t geschrieben = 0;
    while (geschrieben < daten.length) {
        ssize_t n = write(fd, quelle + geschrieben, daten.length - geschrieben);
        if (n <= 0) {
            return NO;
        }
        geschrieben += (size_t)n;
    }
    return YES;
}

int main(int argc, const char *argv[]) {
    (void)argv;
    if (argc != 1) {
        printf("abgewiesen: dieses Programm nimmt keine Argumente\n");
        return 2;
    }
    umask(077);
    // Meldungen der Systembibliotheken sollen nie auf dem Bildschirm landen.
    int nichts = open("/dev/null", O_WRONLY);
    if (nichts >= 0) {
        dup2(nichts, STDERR_FILENO);
        close(nichts);
    }
    int ordner = oeffne_ordner();
    if (ordner < 0) {
        printf("abgewiesen: Bilderordner fehlt oder ist nicht zulaessig\n");
        return 2;
    }
    int kopie = dup(ordner);
    DIR *liste = kopie >= 0 ? fdopendir(kopie) : NULL;
    if (liste == NULL) {
        printf("abgewiesen: Bilderordner nicht lesbar\n");
        return 2;
    }
    // Erst alle Namen sammeln: waehrend des Lesens entstehen im Ordner neue Dateien.
    NSMutableArray<NSData *> *namen = [NSMutableArray array];
    int uebergangen = 0;
    struct dirent *eintrag;
    while ((eintrag = readdir(liste)) != NULL) {
        const char *name = eintrag->d_name;
        if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0 || stamm_laenge(name, ".vision.json") > 0) {
            continue;
        }
        if (stamm_laenge(name, ".jpg") > 0) {
            [namen addObject:[NSData dataWithBytes:name length:strlen(name) + 1]];
        } else {
            uebergangen++;
        }
    }
    closedir(liste);

    int neu = 0, vorhanden = 0, fehler = 0;
    for (NSData *roh in namen) {
        @autoreleasepool {
            const char *name = roh.bytes;
            size_t stamm = stamm_laenge(name, ".jpg");
            char ziel[96];
            snprintf(ziel, sizeof ziel, "%.*s.vision.json", (int)stamm, name);
            struct stat s;
            if (fstatat(ordner, ziel, &s, AT_SYMLINK_NOFOLLOW) == 0) {
                vorhanden++;
                continue;
            }
            NSData *bild = lies_bild(ordner, name);
            if (bild == nil) {
                uebergangen++;
                continue;
            }
            // Zuerst belegen: bricht die Erkennung hart ab, bleibt die leere Datei, und der naechste Aufruf
            // kommt an diesem Bild vorbei.
            int aus = openat(ordner, ziel, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0600);
            if (aus < 0) {
                fehler++;
                continue;
            }
            fchmod(aus, 0600);
            NSData *json = nil;
            @try {
                json = erkenne(bild, atoi(name + 65));
            } @catch (NSException *ausnahme) {
                json = nil;
            }
            BOOL gut = json != nil && schreibe_alles(aus, json);
            close(aus);
            if (gut) {
                neu++;
            } else {
                unlinkat(ordner, ziel, 0);
                fehler++;
            }
        }
    }
    close(ordner);
    printf("bilder=%lu neu=%d vorhanden=%d fehler=%d uebergangen=%d\n", (unsigned long)namen.count, neu, vorhanden,
           fehler, uebergangen);
    return fehler > 0 && neu == 0 ? 3 : 0;
}
