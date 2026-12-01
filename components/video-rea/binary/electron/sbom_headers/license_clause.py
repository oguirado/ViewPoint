# SPDX-License-Identifier: AGPL-3.0-only
"""Decide whether the pipe clause of a leading package comment names a license.

The grammar is closed. A clause names a license only when one part of it
matches as a whole:

* A clause splits at each vertical bar. A copyright marker, the word
  ``copyright``, ``(c)`` or the copyright sign, opens a notice that runs to the
  next semicolon or to the end of its segment. No period ends a notice, so an
  initial such as ``A.`` keeps it open. Only an explicit sentence, ``Licensed
  under ...`` with the word ``under`` whole or ``SPDX-License-Identifier: ...``,
  that follows sentence punctuation and whitespace resumes earlier. A phrase
  that only starts like it, as ``Licensed underneath``, is none, so the search
  passes it to the first genuine one. The first such sentence ends the notice,
  so no semicolon after it bounds its declaration: that is the whole remainder
  up to the next notice or to the end of the segment, and no later sentence of
  it restarts it. The next notice is a notice in its turn.
* Any other text of a segment is trimmed of whitespace and of one terminal
  period. It must then be a standalone license expression,
  ``SPDX-License-Identifier: <expression>`` or
  ``Licensed under [the ]<expression>[ license]``.
* An expression joins atoms with AND or OR, or attaches one with WITH and a
  recognized exception. An atom is a canonical SPDX identifier, or one of the
  bare families followed optionally by ``License [v]N(.N)*``.

Nothing is derived from another name. No family stem, as Python from
python-2.0, and no word inside a phrase, as MIT in MIT support team, is an atom.
"""

import re

# Canonical identifiers of spdx-license-ids 3.0.23, its index.json and deprecated.json.
SPDX_LICENSE_IDS = frozenset("""
    0BSD 3D-Slicer-1.0 AAL ADSL AFL-1.1 AFL-1.2 AFL-2.0 AFL-2.1 AFL-3.0 AGPL-1.0-only
    AGPL-1.0-or-later AGPL-3.0-only AGPL-3.0-or-later ALGLIB-Documentation AMD-newlib AMDPLPA
    AML AML-glslang AMPAS ANTLR-PD ANTLR-PD-fallback APAFML APL-1.0 APSL-1.0 APSL-1.1 APSL-1.2
    APSL-2.0 ASWF-Digital-Assets-1.0 ASWF-Digital-Assets-1.1 Abstyles AdaCore-doc Adobe-2006
    Adobe-Display-PostScript Adobe-Glyph Adobe-Utopia Advanced-Cryptics-Dictionary Afmparse
    Aladdin Apache-1.0 Apache-1.1 Apache-2.0 App-s2p Arphic-1999 Artistic-1.0 Artistic-1.0-Perl
    Artistic-1.0-cl8 Artistic-2.0 Artistic-dist Aspell-RU BOLA-1.1 BSD-1-Clause BSD-2-Clause
    BSD-2-Clause-Darwin BSD-2-Clause-Patent BSD-2-Clause-Views BSD-2-Clause-first-lines
    BSD-2-Clause-pkgconf-disclaimer BSD-3-Clause BSD-3-Clause-Attribution BSD-3-Clause-Clear
    BSD-3-Clause-HP BSD-3-Clause-LBNL BSD-3-Clause-Modification
    BSD-3-Clause-No-Military-License BSD-3-Clause-No-Nuclear-License
    BSD-3-Clause-No-Nuclear-License-2014 BSD-3-Clause-No-Nuclear-Warranty BSD-3-Clause-Open-MPI
    BSD-3-Clause-Sun BSD-3-Clause-Tso BSD-3-Clause-acpica BSD-3-Clause-flex BSD-4-Clause
    BSD-4-Clause-Shortened BSD-4-Clause-UC BSD-4.3RENO BSD-4.3TAHOE
    BSD-Advertising-Acknowledgement BSD-Attribution-HPND-disclaimer BSD-Inferno-Nettverk
    BSD-Mark-Modifications BSD-Protection BSD-Source-Code BSD-Source-beginning-file
    BSD-Systemics BSD-Systemics-W3Works BSL-1.0 BUSL-1.1 Baekmuk Bahyph Barr Beerware
    BitTorrent-1.0 BitTorrent-1.1 Bitstream-Charter Bitstream-Vera BlueOak-1.0.0 Boehm-GC
    Boehm-GC-without-fee Borceux Brian-Gladman-2-Clause Brian-Gladman-3-Clause Buddy C-UDA-1.0
    CAL-1.0 CAL-1.0-Combined-Work-Exception CAPEC-tou CATOSL-1.1 CC-BY-1.0 CC-BY-2.0 CC-BY-2.5
    CC-BY-2.5-AU CC-BY-3.0 CC-BY-3.0-AT CC-BY-3.0-AU CC-BY-3.0-DE CC-BY-3.0-IGO CC-BY-3.0-NL
    CC-BY-3.0-US CC-BY-4.0 CC-BY-NC-1.0 CC-BY-NC-2.0 CC-BY-NC-2.5 CC-BY-NC-3.0 CC-BY-NC-3.0-DE
    CC-BY-NC-4.0 CC-BY-NC-ND-1.0 CC-BY-NC-ND-2.0 CC-BY-NC-ND-2.5 CC-BY-NC-ND-3.0
    CC-BY-NC-ND-3.0-DE CC-BY-NC-ND-3.0-IGO CC-BY-NC-ND-4.0 CC-BY-NC-SA-1.0 CC-BY-NC-SA-2.0
    CC-BY-NC-SA-2.0-DE CC-BY-NC-SA-2.0-FR CC-BY-NC-SA-2.0-UK CC-BY-NC-SA-2.5 CC-BY-NC-SA-3.0
    CC-BY-NC-SA-3.0-DE CC-BY-NC-SA-3.0-IGO CC-BY-NC-SA-4.0 CC-BY-ND-1.0 CC-BY-ND-2.0
    CC-BY-ND-2.5 CC-BY-ND-3.0 CC-BY-ND-3.0-DE CC-BY-ND-4.0 CC-BY-SA-1.0 CC-BY-SA-2.0
    CC-BY-SA-2.0-UK CC-BY-SA-2.1-JP CC-BY-SA-2.5 CC-BY-SA-3.0 CC-BY-SA-3.0-AT CC-BY-SA-3.0-DE
    CC-BY-SA-3.0-IGO CC-BY-SA-4.0 CC-PDDC CC-PDM-1.0 CC-SA-1.0 CC0-1.0 CDDL-1.0 CDDL-1.1
    CDL-1.0 CDLA-Permissive-1.0 CDLA-Permissive-2.0 CDLA-Sharing-1.0 CECILL-1.0 CECILL-1.1
    CECILL-2.0 CECILL-2.1 CECILL-B CECILL-C CERN-OHL-1.1 CERN-OHL-1.2 CERN-OHL-P-2.0
    CERN-OHL-S-2.0 CERN-OHL-W-2.0 CFITSIO CMU-Mach CMU-Mach-nodoc CNRI-Jython CNRI-Python
    CNRI-Python-GPL-Compatible COIL-1.0 CPAL-1.0 CPL-1.0 CPOL-1.02 CUA-OPL-1.0 Caldera
    Caldera-no-preamble Catharon ClArtistic Clips Community-Spec-1.0 Condor-1.1
    Cornell-Lossless-JPEG Cronyx Crossword CryptoSwift CrystalStacker Cube D-FSL-1.0
    DEC-3-Clause DL-DE-BY-2.0 DL-DE-ZERO-2.0 DOC DRL-1.0 DRL-1.1 DSDP DocBook-DTD
    DocBook-Schema DocBook-Stylesheet DocBook-XML Dotseqn ECL-1.0 ECL-2.0 EFL-1.0 EFL-2.0 EPICS
    EPL-1.0 EPL-2.0 ESA-PL-permissive-2.4 ESA-PL-strong-copyleft-2.4 ESA-PL-weak-copyleft-2.4
    EUDatagrid EUPL-1.0 EUPL-1.1 EUPL-1.2 Elastic-2.0 Entessa ErlPL-1.1 Eurosym FBM FDK-AAC
    FSFAP FSFAP-no-warranty-disclaimer FSFUL FSFULLR FSFULLRSD FSFULLRWD FSL-1.1-ALv2
    FSL-1.1-MIT FTL Fair Ferguson-Twofish Frameworx-1.0 FreeBSD-DOC FreeImage Furuseth GCR-docs
    GD GFDL-1.1-invariants-only GFDL-1.1-invariants-or-later GFDL-1.1-no-invariants-only
    GFDL-1.1-no-invariants-or-later GFDL-1.1-only GFDL-1.1-or-later GFDL-1.2-invariants-only
    GFDL-1.2-invariants-or-later GFDL-1.2-no-invariants-only GFDL-1.2-no-invariants-or-later
    GFDL-1.2-only GFDL-1.2-or-later GFDL-1.3-invariants-only GFDL-1.3-invariants-or-later
    GFDL-1.3-no-invariants-only GFDL-1.3-no-invariants-or-later GFDL-1.3-only GFDL-1.3-or-later
    GL2PS GLWTPL GPL-1.0-only GPL-1.0-or-later GPL-2.0-only GPL-2.0-or-later GPL-3.0-only
    GPL-3.0-or-later Game-Programming-Gems Giftware Glide Glulxe Graphics-Gems Gutmann HDF5
    HIDAPI HP-1986 HP-1989 HPND HPND-DEC HPND-Fenneberg-Livingston HPND-INRIA-IMAG HPND-Intel
    HPND-Kevlin-Henney HPND-MIT-disclaimer HPND-Markus-Kuhn HPND-Netrek HPND-Pbmplus HPND-SMC
    HPND-UC HPND-UC-export-US HPND-doc HPND-doc-sell HPND-export-US
    HPND-export-US-acknowledgement HPND-export-US-modify HPND-export2-US
    HPND-merchantability-variant HPND-sell-MIT-disclaimer-xserver HPND-sell-regexpr
    HPND-sell-variant HPND-sell-variant-MIT-disclaimer HPND-sell-variant-MIT-disclaimer-rev
    HPND-sell-variant-critical-systems HTMLTIDY HaskellReport Hippocratic-2.1 IBM-pibs ICU
    IEC-Code-Components-EULA IJG IJG-short IPA IPL-1.0 ISC ISC-Veillard ISO-permission
    ImageMagick Imlib2 Info-ZIP Inner-Net-2.0 InnoSetup Intel Intel-ACPI Interbase-1.0
    JPL-image JPNIC JSON Jam JasPer-2.0 Kastrup Kazlib Knuth-CTAN LAL-1.2 LAL-1.3 LGPL-2.0-only
    LGPL-2.0-or-later LGPL-2.1-only LGPL-2.1-or-later LGPL-3.0-only LGPL-3.0-or-later LGPLLR
    LOOP LPD-document LPL-1.0 LPL-1.02 LPPL-1.0 LPPL-1.1 LPPL-1.2 LPPL-1.3a LPPL-1.3c
    LZMA-SDK-9.11-to-9.20 LZMA-SDK-9.22 Latex2e Latex2e-translated-notice Leptonica LiLiQ-P-1.1
    LiLiQ-R-1.1 LiLiQ-Rplus-1.1 Libpng Linux-OpenIB Linux-man-pages-1-para
    Linux-man-pages-copyleft Linux-man-pages-copyleft-2-para Linux-man-pages-copyleft-var
    Lucida-Bitmap-Fonts MIPS MIT MIT-0 MIT-CMU MIT-Click MIT-Festival MIT-Khronos-old
    MIT-Modern-Variant MIT-STK MIT-Wu MIT-advertising MIT-enna MIT-feh MIT-open-group
    MIT-testregex MITNFA MMIXware MMPL-1.0.1 MPEG-SSG MPL-1.0 MPL-1.1 MPL-2.0
    MPL-2.0-no-copyleft-exception MS-LPL MS-PL MS-RL MTLL Mackerras-3-Clause
    Mackerras-3-Clause-acknowledgment MakeIndex Martin-Birgmeier McPhee-slideshow Minpack MirOS
    Motosoto MulanPSL-1.0 MulanPSL-2.0 Multics Mup NAIST-2003 NASA-1.3 NBPL-1.0 NCBI-PD
    NCGL-UK-2.0 NCL NCSA NGPL NICTA-1.0 NIST-PD NIST-PD-TNT NIST-PD-fallback NIST-Software
    NLOD-1.0 NLOD-2.0 NLPL NOSL NPL-1.0 NPL-1.1 NPOSL-3.0 NRL NTIA-PD NTP NTP-0 Naumen NetCDF
    Newsletr Nokia Noweb O-UDA-1.0 OAR OCCT-PL OCLC-2.0 ODC-By-1.0 ODbL-1.0 OFFIS OFL-1.0
    OFL-1.0-RFN OFL-1.0-no-RFN OFL-1.1 OFL-1.1-RFN OFL-1.1-no-RFN OGC-1.0 OGDL-Taiwan-1.0
    OGL-Canada-2.0 OGL-UK-1.0 OGL-UK-2.0 OGL-UK-3.0 OGTSL OLDAP-1.1 OLDAP-1.2 OLDAP-1.3
    OLDAP-1.4 OLDAP-2.0 OLDAP-2.0.1 OLDAP-2.1 OLDAP-2.2 OLDAP-2.2.1 OLDAP-2.2.2 OLDAP-2.3
    OLDAP-2.4 OLDAP-2.5 OLDAP-2.6 OLDAP-2.7 OLDAP-2.8 OLFL-1.3 OML OPL-1.0 OPL-UK-3.0 OPUBL-1.0
    OSC-1.0 OSET-PL-2.1 OSL-1.0 OSL-1.1 OSL-2.0 OSL-2.1 OSL-3.0 OSSP OpenMDW-1.0 OpenPBS-2.3
    OpenSSL OpenSSL-standalone OpenVision PADL PDDL-1.0 PHP-3.0 PHP-3.01 PPL PSF-2.0
    ParaType-Free-Font-1.3 Parity-6.0.0 Parity-7.0.0 Pixar Plexus PolyForm-Noncommercial-1.0.0
    PolyForm-Small-Business-1.0.0 PostgreSQL Python-2.0 Python-2.0.1 QPL-1.0 QPL-1.0-INRIA-2004
    Qhull RHeCos-1.1 RPL-1.1 RPL-1.5 RPSL-1.0 RSA-MD RSCPL Rdisc Ruby Ruby-pty SAX-PD
    SAX-PD-2.0 SCEA SGI-B-1.0 SGI-B-1.1 SGI-B-2.0 SGI-OpenGL SGMLUG-PM SGP4 SHL-0.5 SHL-0.51
    SISSL SISSL-1.2 SL SMAIL-GPL SMLNJ SMPPL SNIA SOFA SPL-1.0 SSH-OpenSSH SSH-short
    SSLeay-standalone SSPL-1.0 SUL-1.0 SWL Saxpath SchemeReport Sendmail Sendmail-8.23
    Sendmail-Open-Source-1.1 SimPL-2.0 Sleepycat Soundex Spencer-86 Spencer-94 Spencer-99
    SugarCRM-1.1.3 Sun-PPP Sun-PPP-2000 SunPro Symlinks TAPR-OHL-1.0 TCL TCP-wrappers TGPPL-1.0
    TMate TORQUE-1.1 TOSL TPDL TPL-1.0 TTWL TTYP0 TU-Berlin-1.0 TU-Berlin-2.0 TekHVC
    TermReadKey ThirdEye TrustedQSL UCAR UCL-1.0 UMich-Merit UPL-1.0 URT-RLE Ubuntu-font-1.0
    UnRAR Unicode-3.0 Unicode-DFS-2015 Unicode-DFS-2016 Unicode-TOU UnixCrypt Unlicense
    Unlicense-libtelnet Unlicense-libwhirlpool VOSTROM VSL-1.0 Vim Vixie-Cron W3C W3C-19980720
    W3C-20150513 WTFNMFPL WTFPL Watcom-1.0 Widget-Workshop WordNet Wsuipa X11
    X11-distribute-modifications-variant X11-no-permit-persons X11-swapped XFree86-1.1 XSkat
    Xdebug-1.03 Xerox Xfig Xnet YPL-1.0 YPL-1.1 ZPL-1.1 ZPL-2.0 ZPL-2.1 Zed Zeeff Zend-2.0
    Zimbra-1.3 Zimbra-1.4 Zlib any-OSI any-OSI-perl-modules bcrypt-Solar-Designer blessing
    bzip2-1.0.6 check-cvs checkmk copyleft-next-0.3.0 copyleft-next-0.3.1 curl cve-tou diffmark
    dtoa dvipdfm eGenix etalab-2.0 fwlw gSOAP-1.3b generic-xts gnuplot gtkbook hdparm
    hyphen-bulgarian iMatix jove libpng-1.6.35 libpng-2.0 libselinux-1.0 libtiff
    libutil-David-Nugent lsof magaz mailprio man2html metamail mpi-permissive mpich2 mplus
    ngrep pkgconf pnmstitch psfrag psutils python-ldap radvd snprintf softSurfer ssh-keyscan
    swrule threeparttable ulem w3m wwl xinetd xkeyboard-config-Zinoviev xlock xpp xzoom
    zlib-acknowledgement

    AGPL-1.0 AGPL-3.0 BSD-2-Clause-FreeBSD BSD-2-Clause-NetBSD GFDL-1.1 GFDL-1.2 GFDL-1.3
    GPL-1.0 GPL-2.0 GPL-2.0-with-GCC-exception GPL-2.0-with-autoconf-exception
    GPL-2.0-with-bison-exception GPL-2.0-with-classpath-exception GPL-2.0-with-font-exception
    GPL-3.0 GPL-3.0-with-GCC-exception GPL-3.0-with-autoconf-exception LGPL-2.0 LGPL-2.1
    LGPL-3.0 Net-SNMP Nunit StandardML-NJ bzip2-1.0.5 eCos-2.0 wxWindows""".split())
# Identifiers of spdx-exceptions 2.5.0, its index.json and deprecated.json.
SPDX_EXCEPTIONS = frozenset("""
    389-exception Asterisk-exception Autoconf-exception-2.0 Autoconf-exception-3.0
    Autoconf-exception-generic Autoconf-exception-generic-3.0 Autoconf-exception-macro
    Bison-exception-1.24 Bison-exception-2.2 Bootloader-exception CLISP-exception-2.0
    Classpath-exception-2.0 DigiRule-FOSS-exception FLTK-exception Fawkes-Runtime-exception
    Font-exception-2.0 GCC-exception-2.0 GCC-exception-2.0-note GCC-exception-3.1
    GNAT-exception GNOME-examples-exception GNU-compiler-exception GPL-3.0-interface-exception
    GPL-3.0-linking-exception GPL-3.0-linking-source-exception GPL-CC-1.0
    GStreamer-exception-2005 GStreamer-exception-2008 Gmsh-exception KiCad-libraries-exception
    LGPL-3.0-linking-exception LLGPL LLVM-exception LZMA-exception Libtool-exception
    Linux-syscall-note OCCT-exception-1.0 OCaml-LGPL-linking-exception
    OpenJDK-assembly-exception-1.0 PS-or-PDF-font-exception-20170817
    QPL-1.0-INRIA-2004-exception Qt-GPL-exception-1.0 Qt-LGPL-exception-1.1 Qwt-exception-1.0
    SANE-exception SHL-2.0 SHL-2.1 SWI-exception Swift-exception Texinfo-exception
    UBDL-exception Universal-FOSS-exception-1.0 WxWindows-exception-3.1
    cryptsetup-OpenSSL-exception eCos-exception-2.0 fmt-exception freertos-exception-2.0
    gnu-javamail-exception i2p-gpl-java-exception libpri-OpenH323-exception mif-exception
    openvpn-openssl-exception stunnel-exception u-boot-exception-2.0 vsftpd-openssl-exception
    x11vnc-openssl-exception

    Nokia-Qt-exception-1.1""".split())
LICENSE_FAMILIES = (
    "MIT", "BSD", "GPL", "LGPL", "AGPL", "MPL", "Apache", "ISC", "EPL", "EUPL", "CDDL", "Zlib",
    "Unlicense", "CC0",
)


_NUMBER = r"[0-9]+(?:\.[0-9]+)*"
# An atom is a bare family followed optionally by License [v]N(.N)*, or one identifier.
# A bare family such as GPL or Apache names a license though it is no SPDX identifier.
_ATOM = (
    rf"(?P<family>(?:{'|'.join(LICENSE_FAMILIES)})(?:[ \t]+License[ \t]+v?{_NUMBER})?)"
    rf"|(?P<identifier>[A-Za-z0-9.-]+)"
)
# A unit is an atom with an optional exception. An expression joins units with AND or OR.
_UNIT = re.compile(rf"(?:{_ATOM})(?:[ \t]+WITH[ \t]+(?P<exception>[A-Za-z0-9.-]+))?")
_OPERATOR = re.compile(r"[ \t]+(?:AND|OR)[ \t]+")
# A declaration is one of the three forms. Each captures its expression.
_DECLARATION = re.compile(
    rf"SPDX-License-Identifier:[ \t]*(?P<spdx>.+)"
    rf"|Licensed under[ \t]+(?:the[ \t]+)?(?P<licensed>.+?)(?:[ \t]+license)?"
    rf"|(?P<standalone>.+)"
)
# Copyright and (c) in any letter case, and the copyright sign U+00A9. The word copyright
# stands alone: no letter, digit or underscore adjoins it, so copyrighted opens no notice.
_NOTICE = re.compile(r"\bcopyright\b|\(c\)|\xa9", re.IGNORECASE)
# An explicit sentence follows sentence punctuation and a run of spaces or tabs. A
# capitalized phrase inside a notice sentence, as Not Licensed under MIT, resumes nothing. The
# word under ends at a word boundary, so Licensed underneath opens no sentence.
_SENTENCE = re.compile(
    r"(?<=[.;:!?])[ \t]+(?P<declaration>Licensed under\b|SPDX-License-Identifier:)"
)


def _is_unit(unit):
    """Report whether a text is one atom, with an optional recognized exception."""
    match = _UNIT.fullmatch(unit)
    if match is None:
        return False
    if match["identifier"] is not None and match["identifier"] not in SPDX_LICENSE_IDS:
        return False
    return match["exception"] is None or match["exception"] in SPDX_EXCEPTIONS


def _is_expression(text):
    """Report whether a text is one whole license declaration."""
    text = text.strip()
    if text.endswith("."):
        text = text[:-1]
    declaration = _DECLARATION.fullmatch(text)
    if declaration is None:
        return False
    # The first split that leaves the optional suffix is the only one that can name an atom.
    expression = declaration["spdx"] or declaration["licensed"] or declaration["standalone"]
    return all(_is_unit(unit) for unit in _OPERATOR.split(expression))


def _resumption(segment, start, stop):
    """Return the start of the first explicit sentence of a stretch, or None."""
    sentence = _SENTENCE.search(segment, start, stop)
    return None if sentence is None else sentence.start("declaration")


def _names_segment(segment):
    """Report whether one pipe segment names a license outside its copyright notices."""
    cursor, notice = 0, _NOTICE.search(segment)
    while notice is not None:
        if _is_expression(segment[cursor:notice.start()]):
            return True
        # While the notice is active, it runs to the next semicolon or to the next notice.
        end = segment.find(";", notice.end())
        stop = len(segment) if end == -1 else end
        following = _NOTICE.search(segment, notice.end(), stop)
        bound = stop if following is None else following.start()
        resumed = _resumption(segment, notice.end(), bound)
        if resumed is not None:
            # The first explicit sentence ends the notice. The semicolon bounds a notice only,
            # so it is no bound of the declaration: that is the whole remainder up to the next
            # notice or to the end of the segment. No later sentence restarts it, and no
            # expression holds a sentence break or a semicolon.
            following = _NOTICE.search(segment, resumed)
            bound = len(segment) if following is None else following.start()
            if _is_expression(segment[resumed:bound]):
                return True
            if following is None:
                return False
            cursor, notice = bound, following
            continue
        if following is not None:
            # The next notice bounds this one and is a notice in its turn, up to the same stop.
            cursor, notice = bound, following
            continue
        if end == -1:
            return False
        # The semicolon ends the notice. The text after it is a clause in its turn.
        cursor = end + 1
        notice = _NOTICE.search(segment, cursor)
    return _is_expression(segment[cursor:])


def names_license(clause):
    """Report whether a pipe clause names a license outside its copyright notices."""
    for segment in clause.decode("utf-8", "replace").split("|")[1:]:
        if _names_segment(segment):
            return True
    return False
