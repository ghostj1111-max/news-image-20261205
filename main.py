#!/usr/bin/env python3
"""Draw one front page summing up the world news of Saturday 5 December 2026.

Entry for the make.fun bounty "Sum up 5 December's world news in one image"
(news-image-20261205).

The program uses only the Python 3.13 standard library.  It reads no file and
no network, uses no randomness and never looks at the clock, so two runs write
byte-identical output.  The type is pre-rendered glyph coverage from the
DejaVu fonts, embedded below as text (see FONT-LICENSE and tools/gen_font.py).
It writes /output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png): 1024x1024 PNG.
"""

from __future__ import annotations

import base64
from math import isqrt
import os
import struct
import sys
import zlib

WIDTH = 1024
HEIGHT = 1024
MAX_BYTES = 1024 * 1024

# ---------------------------------------------------------------------------
# Palette: ink on newsprint, one accent per story.
# ---------------------------------------------------------------------------
PAPER = (0xF3, 0xEF, 0xE5)
INK = (0x16, 0x18, 0x1C)
MUTED = (0x55, 0x59, 0x62)
RULE = (0xB8, 0xB1, 0xA2)
PANEL = (0xE8, 0xE2, 0xD5)
WHITE = (0xFF, 0xFF, 0xFF)
RED = (0xA8, 0x2A, 0x22)
BLUE = (0x1F, 0x4E, 0x79)
ORANGE = (0xC2, 0x5B, 0x14)
TEAL = (0x1C, 0x6B, 0x63)
GOLD = (0xB7, 0x86, 0x1C)
SKY = (0x9C, 0xB8, 0xCF)
SEA = (0x5E, 0x86, 0xA6)
SAND = (0xD8, 0xCB, 0xB0)
GREEN = (0x4E, 0x7A, 0x45)


class Canvas:
    """A plain RGB canvas with the few drawing primitives this image needs."""

    def __init__(self, width: int, height: int, fill: tuple[int, int, int]):
        self.width = width
        self.height = height
        self.buf = bytearray(bytes(fill) * (width * height))

    # -- pixels ------------------------------------------------------------
    def px(self, x: int, y: int, colour: tuple[int, int, int]) -> None:
        if 0 <= x < self.width and 0 <= y < self.height:
            i = (y * self.width + x) * 3
            self.buf[i] = colour[0]
            self.buf[i + 1] = colour[1]
            self.buf[i + 2] = colour[2]

    def rect(self, x: int, y: int, w: int, h: int, colour: tuple[int, int, int]) -> None:
        if w <= 0 or h <= 0:
            return
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.width, x + w)
        y1 = min(self.height, y + h)
        if x0 >= x1 or y0 >= y1:
            return
        row = bytes(colour) * (x1 - x0)
        for yy in range(y0, y1):
            i = (yy * self.width + x0) * 3
            self.buf[i:i + len(row)] = row

    def frame(self, x: int, y: int, w: int, h: int, t: int,
              colour: tuple[int, int, int]) -> None:
        self.rect(x, y, w, t, colour)
        self.rect(x, y + h - t, w, t, colour)
        self.rect(x, y, t, h, colour)
        self.rect(x + w - t, y, t, h, colour)

    def hline(self, x: int, y: int, w: int, t: int,
              colour: tuple[int, int, int]) -> None:
        self.rect(x, y, w, t, colour)

    def vline(self, x: int, y: int, h: int, t: int,
              colour: tuple[int, int, int]) -> None:
        self.rect(x, y, t, h, colour)

    def line(self, x0: int, y0: int, x1: int, y1: int, t: int,
             colour: tuple[int, int, int]) -> None:
        """Bresenham line, drawn as a t-by-t brush so it stays crisp."""
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        off = t // 2
        while True:
            self.rect(x0 - off, y0 - off, t, t, colour)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x0 += sx
            if e2 < dx:
                err += dx
                y0 += sy

    def disc(self, cx: int, cy: int, r: int, colour: tuple[int, int, int]) -> None:
        rr = r * r
        for yy in range(-r, r + 1):
            span = rr - yy * yy
            if span < 0:
                continue
            w = int(span ** 0.5)
            self.rect(cx - w, cy + yy, 2 * w + 1, 1, colour)

    def ring(self, cx: int, cy: int, r: int, t: int,
             colour: tuple[int, int, int]) -> None:
        outer = r * r
        inner = max(0, r - t) * (r - t) if r - t > 0 else -1
        for yy in range(-r, r + 1):
            span = outer - yy * yy
            if span < 0:
                continue
            w = int(span ** 0.5)
            if inner >= 0 and inner - yy * yy >= 0:
                iw = int((inner - yy * yy) ** 0.5)
                self.rect(cx - w, cy + yy, w - iw + 1, 1, colour)
                self.rect(cx + iw, cy + yy, w - iw + 1, 1, colour)
            else:
                self.rect(cx - w, cy + yy, 2 * w + 1, 1, colour)

    def polygon(self, points: list[tuple[int, int]],
                colour: tuple[int, int, int]) -> None:
        """Even-odd scanline fill of a closed polygon."""
        if len(points) < 3:
            return
        ys = [p[1] for p in points]
        for y in range(max(0, min(ys)), min(self.height, max(ys) + 1)):
            xs: list[int] = []
            n = len(points)
            for i in range(n):
                x0, y0 = points[i]
                x1, y1 = points[(i + 1) % n]
                if y0 == y1:
                    continue
                if min(y0, y1) <= y < max(y0, y1):
                    xs.append(x0 + (y - y0) * (x1 - x0) // (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.rect(xs[i], y, xs[i + 1] - xs[i] + 1, 1, colour)

    # -- output ------------------------------------------------------------
    def png(self) -> bytes:
        raw = bytearray()
        stride = self.width * 3
        for y in range(self.height):
            raw.append(0)  # filter type 0: None
            raw += self.buf[y * stride:(y + 1) * stride]

        def chunk(tag: bytes, payload: bytes) -> bytes:
            return (struct.pack(">I", len(payload)) + tag + payload
                    + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF))

        head = struct.pack(">IIBBBBB", self.width, self.height, 8, 2, 0, 0, 0)
        body = zlib.compress(bytes(raw), 9)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
                + chunk(b"IDAT", body) + chunk(b"IEND", b""))


def blend(c: Canvas, x: int, y: int, colour: tuple[int, int, int], a: int) -> None:
    """Mix colour into pixel (x, y) with 8-bit coverage a, in integers only."""
    if a <= 0 or not (0 <= x < c.width and 0 <= y < c.height):
        return
    i = (y * c.width + x) * 3
    b = c.buf
    if a >= 255:
        b[i], b[i + 1], b[i + 2] = colour
        return
    na = 255 - a
    b[i] = (colour[0] * a + b[i] * na + 127) // 255
    b[i + 1] = (colour[1] * a + b[i + 1] * na + 127) // 255
    b[i + 2] = (colour[2] * a + b[i + 2] * na + 127) // 255


# ---------------------------------------------------------------------------
# Type.  Glyph coverage masks pre-rendered from DejaVu Serif / Sans by
# tools/gen_font.py; decoded here with zlib and base85, nothing else.
# ---------------------------------------------------------------------------
# --- FONT-DATA START ---
FONT_DATA = (
    "c-rh;cVHAn+uuv?5JCvO_uh*Fq99E`K}4lUl_n?(3L?dhAOb3aAc_cB5b4+u1Zh&G_Yz7%dhd6+`F85g%+7A2BI5UE{(#H;p"
    "1s?hoq6Wz<2`B2q;XGcjzRBe^|iWMpf*&itZAO7G)@1jnEr1SP4j|(1!!Rq(c8lSw@)?J>XEJ~Mwg!(cl9;8v>Ujq5!dxA?h"
    "53(K0!UvT#q&xb^XS7Ju2UWrZq-gFY{eNrhCw|7}(WV=-LCjf`qQm<$KVyY4Sa2+7t3UXj*gm9yG1E=^ivKLB0n~y97Yx+tp"
    "R5HsE;f%{l&j&lEh+-bPRPJp6{naF>y{z0T<BPrAOdy-<4v_3ZWGe{#@?yr{VW<d3SF=DiKgwg^1ij=>AM>K_Ke55Lfh{-?W"
    "(+W(VQP1F2aquE|VlNK;qP%og5SM*QUmDew0oUAhZv|LF9FHdm5Ps1V6AQep|h^$2)SHq9xR7ArdG8TQjrGGl7{Iyk(s5bmm"
    "7k>IkNfgC+>v%}?sEVc*L{_1X>-A6WFaezltXt&WOoZDK*w>7`xNnuCbY4eNJmIIIkZ7EWrZhx0qmL`##|A2*Cm}KseT-z2L"
    "2lA5tyA98Id)4!AklLI=w<W#VDw!~gj-G6^#%I4N&l1|sv3aNkZ1_}<e8#>I;<R}HIS$x{L~VDnxmp|#OcT-W6$lXB5DYcrR"
    "d|&`lq}=710Dp^aT9mlc|5&qr4^fL?8lwY7alXuA)ItbP9c(35hyLcy&$l{R&EUS|zQvJPTj7VRLsU?9t`j-Pf`JaNRok^(&"
    "qHB((okVX9<re$1B}snzDmG(r|&&pc5dfH%tY{!xO_3jmwF>8%aV7vQfDT*bKamjyThqE3eadq;AxAHJ80+;hLp!No8<kAr*"
    "gU!INN{OLaGQTv%ZYV;B%{3tgXH<t`3E#n)7@yg#hQXF%?_0ovOj1sRObXg+U=p)YGKHp^v_~-H+_;-Al$J?l8%V*PxmI4;5"
    "CzBuH^QR0c?V>Q(5F-W&22A!Y0=GhNJSXFg<Kc=3KE}b(p&a}WeS?OCxVIF8Lr+4~RbLPw6W+Whv@8H`)}0iEE`CcBV5!YFc"
    "8BsW?9Ug$qn*S7Dc1AN?@q?#>Tfgg+=f>g|Cg4(6<k9X$0otKqU*m^P|t%)PbE4NPc7{%61H+ndS1o7Y@GI1;OFI00M7DLwL"
    "H{7vwHdWg#7wec>{pbP)GhNcfl{4t$&yeKkPE@TW8f@@r0PEwADY|3k2S+bE?!bJmvcchchx1efp5}cQEbe2NA15A9LZyBe>"
    "i9j6OX*1xmDHQqjjGPIuQgHupW^pd~{%5q*q>AJg&3=>xG$dJor)??e|xQBg3lq(pguvP5#9XjAU4e|TDc-3!nYmt@cW0c1N"
    "mSNYu}5w$~jJN;8z^r^l6>2-Z&H8Ibjou+qGJqLfa+|YZ^?B&-3zV{gT-u1oVRx#DY<mS>oC`mk~e;8mfi68vrRFX64)F)_u"
    "2I=qOS0woi`0`R}UfjXC4J<Cx*;rm3{r}c%r*nT1pdzgA1mGS0|NG$RUTz#X(X7Lh_8S1#^sfj)7M7lR$9DK(mYHy{-rZaO{"
    "{@KW!moM`%?6XqRa~DXTj7U&5I>6^7chZ`Z;SLzx+<KWXb$XzT@4WB`x0Suou|!!A0iNpzP&2?xJD8X4gqix?fTX5b^||FKp"
    "%e)DaYttUC^ge#&_b2z7Yt+lbEpYmBa3{A!fX?`6-=phTVXwTlm@g@q}%4HZ+O;fkrXUk4lAU#d+~u-y2SP(Z2$t0eJ`L9lg"
    "na<wP>|=`X-Lz0xEAy{z4wX-F%V4!{cj%9d=4c7N_KiNwjJL~Wt}SC`V9@dxLU&8nu(a+46>txfnYX=TTLekeN4m38ar#(85"
    "qgj>w!MqAwCR;4C;)+O(EO0rQz>U+O=3BS5CGOg%JWg)Vh=J?MRSr&8?@Yj7z|9-=Q?h8!EG`)%zbXzgqN4$=2X&=xhQt1Nh"
    "5Ra3w*y6CK^Sen1-zeY<htScTPypd!N;uw*>cNA?`x?WUSxK8qc*U23eEFmWUG?+mkAs<{H?O;ru52Wh(@J-wLS<Gv&H%cWe"
    "%^*bee3L+LkLspE}^SYGs(vu1cDs42eFKTxSAT>)%p;+%@|pa{^;!_gx8Qf;hPSeC5TLsfr07x&wg}Tp9{yE#m`h{BmGpA9z"
    "X@UBO#jOI8kNc)RkYuP`aFU`RVKas<&k5e}}!Bk(6+c{!~M0Zz$>f-FS)Pi~-&(n6A;=s%Lb)K*{nr!R2kzx78sVt3^eiYzp"
    "b)RovGo;TB)fnuYXhX7_*S0=vT>4c%lC?TdS(O-b*PttX%1r`a}x&Gn5k3Df(UE#>}7A%wv*1?4jTr$-%{=SDM~raA7N^7V<"
    "E>8|9fzb_hsw*&vZJY6k)Dm;ZOh{2M*{4V_Cf4<e$#gpb}j|-P9C{Q|_GfD2My4or3%sLO4ku7i6T0=B%e-OC*!|AYZfxytm"
    "xJ@oItrubl7X-ntF=j3g$-<D{P6!u2jpyMDe4kG&?yR9O4T%1<Eo7<jeSw7Iy=xZ60eF`0e4cdnlbv?3-KW?sL35MGPd1pIB"
    "AvBVoi+K+y{gN%sD6mvQhU|SKPE_Ws>ci<10os`$u1#^p?z>?l+fv|dL7zG#f#HC@Me5moN!ICjMH7R^`NPAUeXtyH~VCvDJ"
    "|P9-s++vQt-Zy5PO5(%`;7J=u23iZ|>CB$NU%df9r^=YQ=bknRE|GdMnu6sgKs<QfG^c=)NRPBpAK$3$>))<FGfmrDU~58c1"
    "vvv3EW;3W_&De5CJ*q(7ieXI-IlEPiDhgw8s+(<v-{PyEKfiz-R$fY7-CcjgMp+{a`dHsd>AC7r|h&X-8%WWMt`(mBgyH<xW"
    "{qg0*B%auQ*yrspen<tN%<D(dm-wPZ%I>-@<*Rj697e`+4Jb`c?>N_98_ccJ%CZW1{f@Rz*ED^-It~C-SE!qKoD`lGA2_qcx"
    "oKIg+LS6_fCz_2A`a^i{LaQo*)5o5X`IF&c8ffnBA~BA(--S|Pvo(^~*Frm$_i1qL9-=VU#0CjyE}II6a*6|qk|j0Ai%u-=E"
    "=3ISr&5l5;PwnhBkqD6r_u+=n$|H9q}&g6+pLd>M>Xu#1YO2*0;j&yCB4DvkAcr!L$Be+3qs_F|2Qo9Uw@9{ZpEiUe@#AsyJ"
    "h@z!W>G^PSgKP>YV_RdqKN=`nynIU4Ybp-zqp<!0k~ES%-2y#Ix1)nkR|{3DZ1gxUd@Ka~9la&pmwG>)-+uQroXDAq-XMclX"
    ";2to>`Scxgqgz*dhq=!<DJG}$MPd@V5rd_fV>9U*$c#>?CMZYC;vcXuCAeG>mzO<(qChc1a<8nqqZKXcgzFRC_;uvtJft<4d"
    "|6RHdN#H0PkgLD5FoVp@%rCcC}h+rhHI9rih*pF<ig9&K`xH&lucj^5u5YPLOCavOqCc4hz1&!k6v=T7FbD1el<)7=h>sv$e"
    "?yKq}gGYYQiQJp-GD%>%5WrZ)C0NadlSkboT9`H}iHZ37JF`d)Ihhyr9#&m++0M%wS#?4+ULJ(TvRDu9O&akb-0ks#!BOZ1;"
    "35|)%07u_WoHTu$j#*h(-KZe(S*JmFjA7P-JAyE4+XKk9Kj>9NR2$?+=F>0@cwi-fn_7}2eM2LMYn6bnku_`pp6~yG81%-Cv"
    "bktYI2AGGW0zx3DB9G8>3Xd6c~l<A5Tf91}7(82jxg{oBiZSE@ZRjT)^JYetAd|^}tkF!{Jm62Q)jL=LlL;ha_$904hb22E("
    "|b1;wB-iS6;%Dsj@jqy3znH?v%6XV*<AZ(b{po#Skn-&7UBz_sFzmm$cdLBC^b_?R;O4Zkou0KUa8By4a04FB<<VcHT_Sp;5"
    "Im+2DqzactNjsPL(fyOT1FPdi(d<1Jgs47{G`x+B~4_6;8L_&8bf91-4m7D0VY2+^!8S)Sv9Hh6=0b`+_9Vpy|w>Vv*@I4eB"
    "OlLQ9kqZ8dXPGx$Z>NRz0^2nBR|1e?S{ei1&~JV9blyT{@!QsSj=T@wSw44HgX40eMn@Tkv-Ob2ydU6gjS+6?jZvEeQQWsn?"
    "|Y_bRUAnE>_A{V7eNx?sQyvnTstT^M;;YsYDsL$yK0!H*5Rq$mJ<!!T{!I@+gwvem-eeqe))M}6-g0OnS*7q*l=h7_qWweE7"
    ";Lt?r%}q`RV63yub&nG*L1GolQTNYAwEM?M~Q8w-I012)~}srr5~Ft)LAg>6uImSYN>TpOn-xEaBf_mlZsF7-EANHgb6pTm="
    "6I;2edT+4eTTP0h?8xXWu_ABj$LrAM9o`sG&QZIm6qTMV(dJc+lu{%-!6i)|$M+B4OBi??2oOSxKi0p3MSl`WG9o?e-Q<HO{"
    "=mvUbObNOj!3G9k6;ED$PCcXSA21l74T4eh)^Fj*GQ^L)K?bFmAq;MZ4O!bP~FeSXiD*6>QuV{>>l~=-K_sm!SvfmYqKCPac"
    "i*T4kZ#9Z@_%1Y3qcae?GDHdbe2P3O7GGQeDZ^_@s?pww&}93V8Vo_(>RM(L?h3%yoK+o0GbM1!5f3{iLc{(#-sH}~C7~ve*"
    "kAZD1NM(nn}rBm9NevNGlgUj(P!4$<G0dX>Cwl&nkv3sN1Hk4#IHF&z#%CrQrlTVgp+4B4)Q7gD3#N|=>Q(SNX3?^6#syO^P"
    "8A_z?ne?{IhW<J?Z5=44C5;Whp#XIg5fRJW&Z(qHurB)^=G@g*x_%Rs>0M`hdo!R4`#dbw?kkQ9-6)gIA3aKRw<Y%E{oAcU9"
    "q|+|}UpXfHECK;^#csIGLZlJc?dC5#9}siV`H&@E|;dg;<92Wp1W#-2g@0&@;4->9@n(tQ)a4q@1-R<WJJ@gBVEjDGnF3WEn"
    "Yn9bFZ4Bl^yVL7UcWff;ISVhB;s-BPo<`DU%=jsP}mFl#RN(V+Xb%J7zWg1#UmFIquw*I*JqD$WQo{69CicHGOOS*n&<<xt*"
    "=WK4FCcr6AZ{!i>=xzpfu#rcif`f0`!XE%TxS2jF^DJS{BLMtx%o3iUk6aZ?xO_SQFKL#ruBsjPvV?o-%&L`U1qbT-_d?AQo"
    "~N&&5KFkRizHYoVUGhe8czw210bWKC0r(zg^;M=Zvi;!X$g1JADIfVW;oy~01Grrcs2kxf-K?kPD{tjG2XWEmte6Svz_O6DZ"
    "J41U?u-H+=4KJ0G%0Bw&Fbe_}$g;*LFUFe;sZy=Wv`e`O2OJPX?Re8owA1mHu&g3BH^zJay^_5eDv+T}yk1cm0+U%oN~Qs;W"
    "IjH+N1G=-i`%qzUNKn>t*-BHcgVQa|NU0-sUC%LTissm-yM45*1ua1I!aWeAdNwh@A!tT8)Q83ywX04i}^(HQ)NfmU@(YM~D"
    "27^6o0Wm%OB7#yUFZ<JduvI1dnYf7VF@6r#`*h4NUV1#*=XH7Q5Z=dd;#))FV=aPlcQFr8`pD!llI1{hznlH??mKIxoK<@>+"
    "u4Uxsrd;0l^;=Ih@fA%2A7qGkvyexhPLpqTp?O<BGP-7nPo*dKNH7TwpGk$2`2yV4EoNV!Kurew;t2Hgl7jZWP;l|+imAnVB"
    "=7r4HCmfINo_SuqCoR~)G%=f#Ow2B`fpLWDHk_ATb6^*6TfQkCv3aRexGfMo}@EYP{2;mnN`~8TUFn;;!I+*IY(Y{eIUxmG$"
    "fzQ<rWNXipP-HV)AQ?vUj{-=cc)a4S*;;vlV&Ta8YtUX3S$``6(uAdVK*OpzENfWEw$C9R$Pyw!;c;D)0`|mt!fYvvh0J<C}"
    "|Tx<{n=U^58(EBTvvfa0WKp{~&&k`{o~R^LSYS0b~C+>a;nS}KjA_KYzjMq#e}MO~lr)5+`Sox@rmY5nET5>>Z|g?Svhy}fB"
    "hhCT7wp~#Hf*t6eF<Q$N#q^<u=weXZ9Th{I#_=W*XRW^bXxg;ht3{|;X{#I~M0`IXg!7zO##@}kE4~#bjX!GqQ+lvF@Y%hkM"
    "?$`j!i(@QJ8I%`TU+fP{!%VWg7|z<bK+AxfXj9m-CdDdPU+fDN!<Q^ChCz_=mKXcnkfV!*1`|BvgDfw;CYC;v8gw}(SY8b4H"
    "^}wEq!0t^i@mN&!2x1}>?twW@?vP-e8uwOq3VlUtG0fR4sUHZ8<XiwzOjGVSUFJA_r+L#vAKT{;^nKIH!a86hLBQ@h$u;e!+"
    "h$lmTi12<Kj`lRMwG?@PK=}7ki1kLx6J7gZNLHev#{K2oaq9sfJ{x`%J8O#&)d+q7b@Sy1EP(5@ST4Q;+ynemX+=9P7^`<?#"
    "1zME>rD{@R8AIAn-heX*FIFrb8Y?axhyRb4|~nkkI<$-z>Xc&n`jm@q|*4)+*#QhZ<8tGV2maPk&*bS&;ubs`q(a#?UkFmb!"
    "=#joT6DNXbfz&{rY9muOI>h<(~-V$6Lqvc3}p`;_x!GHHf<{1FI^M8Y^bFerA<l$OF-B~6p722&AP=&`Nd`Ae*s4zYxhs8wr"
    "rvkB9;vq55_8B@;eW)V=M@*1$aL|SETc={)RVEP?FO{h+j<?JPk&C=?RQnsTaLVQ9yd_(5zqvnNipzGT-aNW$N>k3ts$vFSJ"
    "!bE^oRk-TX8X)Go+ftp;tl?X`it|f>Otu?_wuHPvgFcBJwifyVpr5T!?;W`)Icgys4C-8_=7#jKtTqj8tQ8lrZFr%nL!RsJY"
    "t)!K<}rrXwoOF_bCb!N#5HnXn{2FCsTIfRudRavTUBfsYxG^zmjD5T|uNVeL0Tu8*g!I;3rX%uPm`K%$Pirl*7Uzf#@_Qfp;"
    "HC)|7~3;zdAPLPe(G?Wbl>ax)hm3J&gZ379;#Lv#7L@Dq?_+Ezv`Y-FF#3MWkaIR~P0(l32A(1)$|F6!Nm<ny@H4oJGbcU$b"
    "0yG*h;--_eqmlABeq6;3PKqWXTGWe2srST4U#*c^7Xjzr=f8aS^UyKmQS=cVrE4<BYya-a-Dgp>tJ5*D%hR+W35FRDG<8vQ="
    "e=IuF<xDxd=@l^uLBA(2=(8xP71yw3roxxWncG?zj#}jM$+=ImrLfq=XmKv$Lal6>(9&4oD&-kfaWO0-y|~)9DOo$)YIm&Z&"
    "zJQ}E9v=inXhN16!&&Z3O1w9Tg8IDA{u}^Bl5A**C|;$hz;&uZnP`>PmH$O3;D71w~;ygj+Dx`L`r1c#S3J*@{!F6gBq!tXe"
    "d!0$ex}U#OqL8#iXuCb>2w_t4|iI#$W_LoaH>cx;(L!7pnqy4db7!ElE5ouGP@W+Kxi-kR46!$H}wXmsytaM8w%TFUBtD2r`"
    "<<r+|HAQt;qk^6fKRJiDyo#m>VM&3aAa_ipjrXGRSZMY$Jw>GRqgb48}0LEE?+iCfgxRMo_@^Gc4-rLO3zaA6xVn=asf*Vj+"
    "8b>2IF92{afc7$km6}wkJzbW&ZM|>@b`f)`fmUs446FKhtG?jb)kJ?&Pb@6**D<>CTf47;%k48*5%8mGi*Xmf%)th~jcc@IR"
    "tS0m5w1Rg+?0eQiDGwa@a{=>-NQEz+D42+wTFnbsEnN#-EqJ;Q{k3V~c~v{Ip2PL^94<tC{D(8v{#&hR#P7b=Uf$;VY<SeSF"
    "mEz>N!vob?#r*$DAb(TKc+-sCQk19J{HcJh?%^jC28?J7GKu%-Rm6PrB|z2@bGqv;(0ZAw8iatbzQ;v&2ra0VsU$Zefip`iH"
    "q7;++N7wAGtlDndO*-KeNYOn0eadR6#_+1GnVaf0JLIHCaINIGIL)+wo!-m}wmC7jxs8_4PyM9lynU-1g<(HQc<P*L(94_fF"
    "1DGY7VXPvwP^_=T+sm`^$1J?ve;q}w|>w1AmuIf)oi(vo`%SS@`v_Vv9D>sePed|p8Ipt8swRIc-L?{D0H`bLT~_4>XKA2)="
    "k>Jqa{dfnFo(WSsj91=CEf_He&-{|@&#gJ=QO!oLfh`p<B*e<jnG6USz338JOM$~ZeJVCx>H#(S)f341!73(TF_l(vBC`yZP"
    "I)zXGP4Y}FFd={N*-(6=c~V#9HDB_gsy33|>Yg^0Z^KOKW3mMEB<D*I4U+#_4g-Zq;-Qs8%9zD(zJS?3i2Q}-Ju@=*tg4Q_W"
    "3xFRL6o>#n2=9I8z9$c&9|5T#J72TZ!U#HodK_3%RB$9AjEgj#bYERYxT8S@;9}4@tZ@pGV-$%PHcR&qmRvSRGEKEj0Rd_RV"
    "%jCQd8Yb;9jFlA$SD4t<%4K;od66yd&y%dwUPOHcb&Cf#>|WQM{9>;_O88{3JDrGN;N<6Z$1EoiTyF^_uEQp2(Ko2{LD1Dx-"
    "Yl4q3p(am|v@`VnuX!S&X;l&5&J4_glVLI9YqUm1=KtvlOp;mO3DOJBApp&yW27E1s}DJ`@UyRbM@>U;VYKJjC;Fy)!(W?u2"
    "ER8)m4#w%NG&{k)*i%!hG>xtrO^4_ZMQ~9NIkj!YcNE*ou$2KQ`nbX}kBcmBsrZMd%un*J1R9alI`T!RTO{|@M#3DmdMxg_B"
    "5&TdrpI;t9xd!b5;vDnLr#4=cB%a3B#X*C185y(?*foMF^G0Q}O$O~2QmY}HMd%ObP1M}G(6pPx_KX7lhq4826vbQ5XdBXSe"
    "-H6~)0sVWH>3R!<d-qVVWBY&)KTi4PHAiAvbx{fm_2$wACfYJj&I0GqpBuMhR;I3h0c|6<CxHz352%lan85cQJxQPR`sdyTp"
    "~bnVbi(Ud}a}vXFr<e*$$eR>Y6Ou&>Q0U`y(aY7>dK3^4AK698@fU9wycPqf<$_k>B;u-$i!RiPa-3tC+)6h1&wcpgBFgM&X"
    "FNLmBsKrNR*-FVD?FYHg?hSk4q#3T^b0%D6HOiP{$i^ERlqEAx#aBYb-ZOF1d4N3;s}^(kGy|A)}Qo;k%sIT}k$eBHgaqUC<"
    "EKyc(I&#P{0NNNAdx)TXGc`>KHpVr<aT;8wC^|Jxc0<`M#(MOJR=0bOJ>x8FQMLQZY3E#Fe;FHIXvk`t-%+Nq<xgv&Hvn*+z"
    "GzPAT70n)lW|;+v&Q~sdBV~xlZ3zIA+5@1-7-y|m2FMO$PR|QU3*ob9rH=!4j<d6fNrhy{o;&eX9p<H?e8qZNN4CT!Kvn$@8"
    "=zev3CBCp9MX8xOM8Pw)>5(EbljExs@!Dt`z1>5NbXg!+_3j7^v>N}V0{g$3V$lUDn-i*m0p#qy&%3SWxMDQUe#&-9j*mtrQ"
    "xhpDe+!lQbu&vA1e+j^~dK|=3dndaVYu&NvkOD1X)rxruR+hrRlF~iTwJe@Hw|nC=6jzMDwcKMWa2StE@2fj~v97Vjk_h<Qs"
    "cGdxqyXDVCPIU)vReNLMBKH+IU1gz*fi(Q_fQ>P%J>;caw3HT+bvCeq4g$bsVuA~t0<+7Z1ihD@o6Xz0^!J0dE;F0vu2O|(*"
    "XD{G<}G<@tmi@^-8_1Fp$MvyyAHR9r;dRN?x%tZP7U#=_7Tje)_n{z8^>U(m8RDJkE%6#%>cv(MP@s%tN+sk^K9A5#GUT+@p"
    "2x>&jt7J{Y-ir}Np&+8uz_61jh+d>bzt|AHVamf)5HW7{p*2wmTWOD46Me{>XMR>h{*2*s+>(EHK^42rG19j`DR`OZOe~NW#"
    "LlZ^%`oz_<1hTW?70?(0M}99yKrgNYGUH0U)R?+ok+-bC0^dUcyu$xrru(O821;mT(W0ZT(7vj`1d%e^l{3Wei>CS%qOD#>%"
    "@j&)X{s1Y=_s`=HolhEs#)|B8I>F=XjE~)Cw&cF268Hd@hKUe3%I~gOSiu!r)%B!hlI=z`jsb4c`DI=^&>g7|Kr?Az=qUT1O"
    "x615#w8xv@9j(29bkK7guLBrJZ*A~#CoLQ#RG$GTF%-(u7Wu=Z-F7WhQk{({Hly@E&ge#>`cSjDbcy=iDd`V4)VU@>1%cqX<"
    "Y`(9Mfx@R~gqP@#pUq#bGqxnaepjZK3&?<4wh>4(i;y1dnxeeo;d8?E*fV$GR>#NbL<o)l#S>zP!KvmgfTG4S2$>Y;{RhFRJ"
    "%~$Cb{tvyi<#bZ6E9KhG`HyniXeS+-gT$wrO7ST>>D-Qm!>d}%cd4D899k$TEA16;&0>S~jA$@=GZo7JsG`}3P|fKHH1Q2>s"
    "7TRmIDN|7Ni`+tuD-`%Lxqbj!Zyr~Dv-XB%N{mVEQ`pH^;J}3fgC-lqGAi_tQ}PZvlRr|P<gO7Ro8|}W7DpK9ThV?JY+}3Tz"
    "uW_sIm+5i=OQ6YuiwjVIvV>L-l|ZHLIqgLEeTBKt;v&=LZWjb1rxkW)?nGm>IpxQHa$MQ??K*Ev~-Bsx4K26g$Q1Xyt-AK<d"
    "lh1#^>^iraCM+~o5+J{lqVPxX=Y8-}=9RSRX%knszY{t8QBIa`bWXDBo~K3m)54!yG!T>A$p?v|%5{Cl~R6kivxN8M=(yH$D"
    "HC_3vx;~yH!j<uuz`tQR0BMWtpy57C8dD2WXJXs6wG|aWz5C5AFR>(2`Uw}=E=$+dKchNPWr;%x<revDw^4iAZ@mcw4H_!Yq"
    "cW5J}!==?1qICwueDS25XkB%SYVD^i65JDmsm1r;l;-7pLMruqk5>BNh-hi+7^A?U-#hsd6*bAn2_-D>;gE*<moEv_MxcX1<"
    "xfp5vSSaW*fZM^Q0dOF%{Hh!Z(8Z{sPr1|$F?vEL^7)R1zQ&iXQn8ey@NNLRJEZpEHDu^R5c4W<rL1EV`b2p!p*VL;xpE_qx"
    "xM|*OXKXRPHX#IDiaOv1+KF+EIB%Nwpl5RHO*0$p<S@1w;x#gcelVgJj<4H?*T-4}K-WjtU+xjuW)*wWHF85FX*)Jh*nKhku"
    "!7Pc4ZzQ)$(<Dusl^MXe>f&q|5sfO8-9QUs0pb$w&g$%LHzj9VA?eg1MEJ|{_+asr-45>8!}goAdY7^(AP6)U|Rl$KK8VY3s"
    "gi1Od3RJJ=tS@e#ID9x1rDhKPPY2GyuHx0MsriJgceCVRiqE7A4%_UW5cX;+LaOtzPj8?}&L8`9(Re+ceaFdgTi-02F?f|+`"
    "KvvctrrF`LG);rj;$`4DF~F)d(|Q(&T)j03sx%_>Ix_%QE~RHooYV{;x^Kzg-b8uMYtI3^M`Vbm1ojvf21m{Q^S7Uj%Fd0yu"
    "wj~zXrZfn{tM9NRoim&Vs)B~p4&}l>C}T^*WdUTWU3DNURSSX7HHD0dK!Stz6F}T+b8HsY10Bt<RkI`I8de_Q#yKrFZ~KKxu"
    "YkTR-kDfK0!vG0!{ev39dIT(9{o~AftRiE`f>o?CaGY1<)na2rGv@ozmi}pu5Zn-?D!WBP91_TRIQpguC&!<KoLIGP{S_j&s"
    "l<7W4JE?RzW9a*dt6Z0A8mR%|P$lkL2!OWnL6v#sqsZN;LIQ=8e&=Ps<4XhMD4_3=2X@^Gt$?RsM&4B%Qt+x0us2<I%L*@?y"
    "rCE?qO&f}}X(P`d4@^n2k{oPx;eiqo9rT-jU2)|qrTm=8Ca008t`)|QE{?oq=_tY791GL(k=&QZ90QWEr&_OW)L6a^pC6%`W"
    "_7|AyB5X8WAX@psYRQ*i6x*4rbPE8dxVJ9`Ru^Q^y?YK%Uos2i-%?+YGK>1L_*CE-0Id7n;({`{=9lan3qWhD3$#xOaMj4ue"
    "H!K{SYA+vh9a>nddC?U25NZ$JJyB;W%K~xti$Gl_Hw}KuPEx=`U0FvYlO=;)n$4g+Y4v`^L!lR^d&ZP*<9dpi4V4~-~?&K?J"
    "r>aat4gsoJ%q>>@M(+Hw3JZRFGGppbOZ6Q~JYBqz*mX3rf-mxWQi6s6Wp30(NA@@%}WUwSWt%(FGIFj(4)Zz{q0&N3=p+(28"
    "B~c;PP4ev@Z;K^OFtMc9HafQtY+k^%~Q0V$Gi6wWB{0=fO|3wTy(D*SQ@09)Sr&s?C(?ExW7Q|7p=bhhG71DPap<IaVn1E~$"
    "H=}@BwfL)ih&$VLCD?2FcNMPaUz$TBv(Qy^M?dgnqiv`f-_p+s1%?LA^+0ljlzzCx&+RzmbKF$bFhS<=Ns+_3(<YhyrHO-Kd"
    "jMQ{muYB3ZrKU5|8-Tl?9i5RT1+v@N(RmuNDDl;7=(M0?jPQI38#=9=QG#igj}4vH#3&)S(vD8+VI;V}W=CffN(La-j!t`@U"
    "&=Og9-9hBrv)A<9388FT@antFs*QOS~r(S$MX##;%7`D>2P6#LeP1v=jk5Sg@TV%VN+pG&i~~?O0FyY`o7P`)>JZk$HPD63+"
    "(mG1an2nmWLEscOxXCsbn;+&uAPLP;)TdOSkaBH4b`6(^phf9ZN*fli{XO09y>>6|Lcagl(KuG)v<1U1%Bl&!{ajR%NwnA*C"
    "?TSS}zQ14<{>0rZzooScS$8!h4u+6cyMsTdM1uZ?ScGZyiTMXb>ULCKM7S9!3y-mt74o2>Pu_i>fGF=HlGmZ(m1GLm(u(;;q"
    "uwGNy5jkD+(-xY49yXoH*%BU(?87QIbmR{g9-otsK<ys5Ic!lv+E9o>^miu>+=pLLLuXvAW&-G1E&xu*WoG@x&lvmC#;;kr7"
    "<@z_3bCsUA*1s_G-l)m8*}*GpI61^{w0O`A=`X2QX0&2GYL3?lkGM9yQD{Jor|65`Djsd2-FvJMd_w=aKEKF3M}0<1_<#>~T"
    "uODiGH&c&{)||u>k&=!>x?A8D(b*+XTrtJ)0$Zt0BJkay#N9LR`{w6GsRlWVlu{7AGPJC1~Z$_vM}w`r(#!LH4FO-GpJ9uG8"
    "I#Ty%q%JfE3&(6R;DQGc5?pQ-bRj1njhr-4+C&%7H`@K|{Jmb1EqbYO<C7nqnk_o4>=}#d>f1fTmBpZ6lrzcDD4AxDqdIp4Q"
    "~g*zt-83PoUAddqG%L2ph%s`LL_LONPF32AxZB%}ulB_SOuoP=~wp(Laa3MC<3ES!WCRwxPSo;xlfjVqLdG^kJ#QjbDONUaM"
    "aA-RG$Tb`wagvtZ<Do8>?E;d#r%1T0NApWVAkcd4$G{H_na?`Uq2H4Ge!|}JsT0%N(1UayZxF!kdcU~QI&@(_K32BXV1YD~F"
    "W<GIUQS7q&X8tfq;NJe2y3%n-pE*CAO@y@0Sv{<aaO1WEs7iy$4P~*<DX^X~N}Rv&YU}d0lx0{_xosWVwmF5N(mEs+hDxjOj"
    "k^$3npS1%_t!Jnxlw)e?V-A6Q^hJj<@%nF1_j&hJEUbTizt`~fYfeQo1}N?hrXh_PF^>gowN%z)khb%3y-0{_`D4fO9I(#w{"
    "cVBUz{D$Y&vf}Y>4JaQm2yWOVV-7hRExdf-lHKG|nkC+?uExDQ@8GZZYCsr62m5IJP3&*$33<^JUM|J_SVG#LOsFaA=M$adf"
    "hjryLQTf2GX(2^*oygC4<`TgOH+3%;(H0;X|dhxhfflksR(gDbu^MD1jAy7Jx8Y@FmU8={78g*n`E`Z{ac5LL}HXWN-2*pEa"
    "rk~+ksG*^G{lw};sTZJJimdFu3s%gGyNTRLG+5DQmyzX3VPHxhT1K+$epq3o__2^OYd(*Z~;EJ&Yf2U$mY(oyf2R{8gxL&Yl"
    "VEK+S&Pq6PXy^AgHqPN$JYL_$+u~8X&&lEMDiQ=|arkLo9Hl<-JOj^BNsBufPKrOBvpT{ygtD1VYTUuL<BPM}skUOy3Jo%To"
    "^ih%%sNXN*SvjV>}RE1^Vsk0$q_uSdOPbmrvFmDg5WqO6ExYbAXvlSM1%R4Oa#&)3^ku#am7{@gO>LGpC<splxb?-y=h^7U?"
    "D$veJSMS>1xq^B0+Jo^Od9c8`3vm2ITgpc$D<sw(~|2sCJ1b7(1{xWwC+h3Tj4gL#`$`$em&^{QD9GJ&UMy(eL%F9PAlX^U3"
    "v?TkQ=IajAX9=4<dHi{*FY`lW;TKw({8{&d^9m^5cj{FPk`M{puYUtJP!Os!?F0{hnEwh&CP^gl1VGX&Fea>iK_EY8X4R*;i"
    "iD<UW&xJwEA<Ry3PHWEChixnShv>=^nv5Wi_wb8egiWk>o<R{<2#{(8o6;TzMY9n7zVF*<RWvXoebTqt7bgPxA_VER=S&>sY"
    "K;QzOj91M<qVjfve9rwvB`3*v+{nm9f^CagL4j?$C}Pu-wX@3!KX^ej0Q%6Nnzg*bFilrG1qFhR82EyjK)j~t@|BcB!K{agb"
    "GlXt^oeLS<$@w>#B;7$T6Mi<PF88YUOap~Z;iS-NZ6AfZoinE=gv#Mux&v<;XU-@&r0Yd{^ajwZVUF@E*faDq~#&5$O$`j0l"
    "4IlM8ED5%|fG&G%M}DMI;GI16d`wNr?>)q6vE}U;Kj_N2R(vr}*RQe5g-AI3wUbv0mC+svwy);*kOLfC&CzhcZs-=mA!f(a4"
    "c{RlYq|#e~)0^oo)n(?M&QXHc*7W9B0jSW)9=4HZ#7nt>e|aF)HQi>8^mMD&n+WGcg=aYq=eMG}0Pbb0}9yQx6}76o}meRKt"
    "@!v8APgjJ{bc~c`;low=3`<2UtR!ISUwQsGC<S0j1+>WwN%cDJ*t>7DLlkx+cDa`T|m@|xKqotje9ijm`ThfG356A_FwZV6h"
    "!U`(4dc-JM+|F{m6PT<SruG=3kxwgmTwk*T5I1V3RhCXtIK`-N&YMvsnUSPeT~ZtyC^G#Ee+i8w>1DnIu3h@ayWHK=vr|45p"
    "Ys*T33iFwTxiLoIF18;X;ihHDmsFMfCjFNl~0Os^m<(i&oFN~+}(ENnF!?#f3TjL3Jb*&esgASOKM(g&J7~HeUBIrWlXr%vY"
    "Gu205;3{koOA5HaMu!{WsEa0)W=%rEO&{SFo0Q+I(z0t^z=`gWj#1gdtx7$=)ij92P4kz<Xfv@uMiWS}8CTnuoF#{rM}r2X?"
    "pLqrRB{i21LpXcPw&5lT4GJ$%IXX~#geXoKs^2YL;{_rP}7$MEAxtRaxrAcmC@*W!EdO5(!9Cju};T6Z*@G|flzO$S-%9;j<"
    "C*$XNlt}yA6q4X}g!T6R9ywL~Bh!Oc<hrH%Xy4XIY&m~+)JRplXN=K@aU1>~ttXDK}hKYOPHSGu4=PvAGlK|K*$$FqeE=_J%"
    "I?gkY^BJ`gl+&LwmN4IrD$KyYnAd<LfQnIV8dsXxSi*wQQIRoR&aD<xXuG5ci#@=5y3OrfaZ^W)))tFa?-}%rAN~xiTBL80n"
    "(2FxqBJcOd)$K-8wD06ZV2~)rK@C%<84VX1u=r6xsa+x1P3VlB2B)UR{3{H-mcBhJ{*&9dq^~teMYpfa6ui(G@|%Cna*z<p;"
    "TGlEk<(pUpZBdMex`yD?J05)3pxUQlg~;l&CEk{DBO#&GLX-ejCLi`7Ol%EISN~Ywf7g;_isJ@NtE7#N^_eC3LQlT~B4&W&s"
    "{sV~o`(w(6YUXsg967;c0bS=J_Gg4$s(E0Pj7O|f;R){!nqm(|hST2)pG?@F+m!gC)NRH-J>CI6^wwR@4YHZG9gfk}i(ii!!"
    "rml4}w=@mQ7#S(PRe^j3drC13mQ~k=v_4$ORc31l3xsoVXLEj(8;E${n;~AkkhR04rU-M-tF2aGUQ~7sSk3Bh8__2AO@aHq;"
    "R~~plVn>?=Wsw(Ku!<!Y&MJL-NVF&Q$Gm`K+bSm67RXkFV}GB3S7*0t(y;#SFoIrC>(B3onZQL~XC3O=yA>i>ls+)~?u@R71"
    "o8lSJc^5IW`38&AAE#a3Otx5Cf@QEQ5vhB19HWjk1AA-NJ1?2NAuZ?Z1Y`?<*G>83F%8u{c*R|0&l45u`)&bq}LqvfrM+ADx"
    "L?jDy#IzG~<;`RW9-u7=BKDz_Ql~N?>&kFe^`Mbz*4cB7)mMFhRD_y?Ofx^yT5_hh&q=Fy87N8-L;>+HJw5otCBG-zcHNS(J"
    ";by{5n`CG$oZ6Yj-|9{=X4!e_G`tb*#TbY=o@Zxvjco#>*JLp_+3eo|HJNPC5eO!bs<uS?`bQVXTrjvX;<vc?nbB~%5oR6*C"
    "hD!56GS-s~Co|J`woyr<WUoi8tvX&CtJk*?}R)$4%GU1;rzvZ}cTv<d=rs^PKt&dfjvOJ^KD48OYo+1U?)M%n4u?651MKppN"
    "GfGnRFdh+OB`#rnpq;<}HsAwbDMToEYvEcgDhjf;fs+saWM_Fvye#T0>b&ba|H7OfsB;K!w4H`()z8UBjdx_j2r^a9)+9sZd"
    "DH&L8+p3OBAs^%Oa9;$ZT^w^88!jJz#)JCg}(+ycRKmlbrgorpGaQ{>fP)3YxW4XZoN&Cc{*~pe$HQWQtwFc<T~Eq^D1F$$}"
    ")6myM~N#T>Ai$@U`1exI7<v=9wUv^7Xa?l2n(qffu<B|4c4_k8PrEz9ju%cnxnGDFJusANXrvAaE|9a)Qn%<D-I63dc9HjW5"
    "ktRwBB~_PM39^)1#z8ziypo07yOnb`~K<kh62&Z5r$MCad{^E!+3Z>_P66QMl?#WnYETMy$CSWeIHZ$s0E+W4KlEopihxkkC"
    "&ENHs$^<lE_S37*M{p$Qk?267%nF`xsE8%B>_&8PoQkt1)S|bZWGB*E>M?aj<Kn@H+LGrt4S(%0?K0HRu;A{kaLatX0mhX?Y"
    "v>SYljCwFZDN@u#9)TSEim{8;g0k^9vO~BWv@D&E(2817`(J2-_3a*-I_herw1B(ehQL46v?1h4ef1};#@vLaXc^R<Vlv;LL"
    "z1>Tl-=g^cX(u1c3oxnQM32&MW8Ie{Gy#-rl=LQzt@K9O9AegCA10}R7t$*KK|y$181YsT`AWOeKMxBox#_+zM7piIJ3V9X1"
    "(1c(7Q|@l0NP1!h^YFihF!Q9IU<^$l`uzdCV~!Xov+Q*78T?bCMLRbfu?s7`fxJc4kGcR(I8BR~@>Q#z(ob725bmGt;4=PLJ"
    "mRORxdS5sMmM+u!(20+RBWu@S-zVbD8U2xJgJ8W}=#%b@~TN3d}-s{;nZsUr?q48v}SH$*EBtZf`ne!vy!QQi=;+c$_{v5Q>"
    "f;3&gni|?W;%N)DjMUz3ztN*%dSs54BKklbV;4pm_Z$#>9C9R5P6t;_0z0ki0WB1&D9&S4KkC?pJ6Cd~VRKVWznL+tfCo}vJ"
    "p9nophFu_TaLIty+X%sM2?jYR%G-;C^kh_*U=n^vOHh0z!NjfUM^vA@vLalTvj-UoClt=3JNNfA++BcK+WY6!!y>@6KoX15i"
    "&l?0JvcL44by;vEc-8yvcI(x>Ib7$IX_nq%PG<KV>PH{l&^%I*|J)Gp$+U_Xg-L0D$KtXoesm~HO5aS_juD1^j^TG;_1$+72"
    "5Q@KVtLZPcH4nCbB-`d^V#kt(?a8FTaQ1+jk|!nS5>M$0KV9PN%7{Jiod&mjz(gJ8NRrL{Dr+TuE7PHZA5`>*W*!Dnm>GNo2"
    "REoyedsL|%;DCJ3rQ9w?o8%wf3(1ifxf4fvEmd(BaF<1yrsC(eGZh0!N@(gfAC_MX*L8uSYKLY7xO*35`#eApZ_ME4=i{CS>"
    ")+0%i_U>>@%ZaScJVKCWX7OA_fzZ9~2B@@qGw>%^9j+RSJf2FoxV2g$N4_sghP@NOv+rP>g7yKt(=jQDSF}~ER>svc6B|6iu"
    "ZGD9W$Bz)UC@asU^3dkL2Wv)+xBm!SY{<9glXGtDo?Ko5JDy=>XVQk5V6T<@3!5avpHUBRE#FEroh}KcK3r6$ofX}pu!Bf0d"
    "11nz6z(p?dcP;a%cL-)Cq$SQqN0w2HUjKJc_4M1)E3~<d`LAf_DvIrSx8WMHT<v=j<El7A1Vb8R^A%hh+k4Zn6^}M$xFjR(*"
    "^db2bHD;Im4B&gb5KJ7_KK_I?!KVRLiI04AXSbyjJj&=|$rsadA1uDyAau0Sg(r_CiX|%{^0$iHzZ=p#cJIQRR&-s@M~Yk6h"
    "2lzHwynqf#l060=f`%VVGC1FKqG6M58c1}AEV)s35v1QmM{-{@Hyyjd}hiwh!yOcMmYF;d(#l;(&-;t@m47q*<`d<g4XqG&<"
    "l)!fL4yPstyp+>VfVLF)ywPE)ZnHkK#DQRKEfwQ5O1$M~>%i#1HRg8$IOA$^;+hJ3U7^Bf?xy0z|fN~2oql6ikH#3jzU^JG8"
    "3EAb-*ji{vVs0;y2@<Z~K?b!*JwZ4^%!C?#{`Dru0zNsfmsDgXpWlEhFXOe)JuSs2DLriY@u;l4#0wjy8HOu;gZ0{mwysjf*"
    "5!EM{okT8^5V|zTQ;IT4J+v&h)g7Jcd(caihJvkvEEY8xAL2A+DjDO>psLsje32Fw1u6wZAot}rEqaCH?_o<VK(zAdRGBc;O"
    "n34{WHH-)O)*nrP>2~{(SE!BA%7t#4}C~F*l_g!kE8W4q>ob4xw<798x5Q6fB2uBJo%|kyw;NXh`rxwK(3;W(VXRgzg$a0Pv"
    "@QzD<m`4g<bm7+n3X3-(3?gC%t9@FHvCydMvPV<YPZdKPOihNxoKjU1yO^9KJLmx^qH4~frIs{P1$TMnI%&TysPIK2Ehp#r("
    "CH~RvO7GUETy)vu%@8Xt>?mvl#Ji9GAH~sR;?rOX%v$p(POo8|2N<tj;HsP;l@^ADN6P^n`Z|qlMILW4n@se>;&~}n6c2PVN"
    "8w}_onIhxglLbd??#pDHW^Is%{8q-tiUA`($oLQu|Iupvi|{{ziyMA*?Q5Yh$=}Dv=*+7j;ufJqbf~Z@A$uQJ&j257<TgxXL"
    "^?=dUan|~v1+v91It+_X^x5Pk}61tb8}0w@>fYY`@0p|_4lgGmkRDsv4Wxw^@w3Be8C+$Pw;f=^T=N-sTn#~n_n{1){DntJc"
    "#V6DMDHYku-kdx@akHCl~8aWhEEy?YXSTuIq~UZ+at9srn@|eRI7(?^}LH5h_>MKFv6%rKs=j@8h!#ALTs09o??h#52JhQJs"
    "hpg`_W|f(CkDT(6LFQ}ekTS+NciJ|(du*K>m&{aE*zZ_lRZXGHH_*p2P@&*&oDawfvPT7U@lck%yUB3vPG?o`K4{{*gSH7)}"
    "8OV;;yZvx2fYkhxD<bb#~*7yIi8=R|Z`FviV0I;is<@1O9tjd06ctxaY=6AEe=aH>GxrQ2N?M$#5zd4S`$QvCh{8%|wLgaO;"
    "=O>0+cOMJfmlQEbuWvDa<%oE4xrD{|-$TM#ws~5-zmbBCL-GC>^MAi8hs<0O|Ngu9I6;If5{!yOxIZPrjn}lmRmgbQNGmO^`"
    "_Py7CA(4%&mrul)b#zy&bWhbS5)sUJ!u{ITy&o6aGJB4^Sp|@FK0O%gGx5BHr`DBMiz%>RT{!SL{>$GF1@6#Pk9=xvM~cJtn"
    "E{Aktr3t0}$d6j));!q&&`96L~x~^U!l5qOnhl1cMkgGdqa!EYx%Ku_oy84P<gsukSHY?H(${<H>3_wQiBDDq2IWi^at0Dtf"
    "hOv8%2{<o|EU#g$)D3{x*InjGi;)8x+*D`g2?#Fe>@*$OAH8HE*&$5mE14llC872$WC6;9tTefx2N>_km?<%e@|d8t<qEPO&"
    "LSm7~*Ka3~+ecs1cMm|j=$<TQ#6Z!qK27VDENMS-+aJCq6pW(tCtw;(V(T&OJ*iKU0i4-l2Lt9;i9MQitiu^7*7j&xRo1(QH"
    "QSS0i$*)zG-f}H{f#ga)F)s=Z)yGNpr)hb{daEhB>ewN4@2LU>GYqC=`?Zc7>4v-kx8!IwCwf#zIpbxM6dPbv*rMe)ub_t}o"
    "Pd@h9wU4can?B_gxKF(ILt5j1TRsv!LQ6kmA8sy3NNqkTk2_C!ozLUO^NtLnkESk@e^$DNe)VzS4Lvd`qVrh?@Wt4@L@m06E"
    "Z>Jh9=D%vCW6cDk8Qmf^2ETwgDGKY!^jr7ZkB=5&rKUZ%!UiL~M(x2d0Q^?LV7S;S$#W=-UfFUlfy46qE8l5R>vB3r{a3EXD"
    "`^@^|4EbZO}@Vg{v6+MdUgo1*eEPOj?7mvA1aRieh2RYHFm7BVdM{{W1BPMTj0z|uzkRj21k{VuX6O_KU)g|lKVsh?VDE{Oe"
    "SEez$KS@ch_=pSX#Kd6w7j{iiz6ukKAU+tf$bEhU~HkF~Xsm|mzCt@@6vy(3D{_^diEvX5v`7TMwC57wznhrI@KsBuPXT07t"
    "*fX^4f*b~r%wAfKqj3TSVtC07^Em|glYlTIK06KrrHJfd92)oo2E1v0(CgKu!Q5|n4cENTjB}g}5*{ILsZlNDD>>?%*8TQ)H"
    "CsgT1~7i`=4AoN<%*Wn9JcfXlZ@!mgS3@=`Xav^Qn*UOAy+Ywf`JRBaJwiBa3z(ea-pp{kV*$CkeFj95dh?`>=xnWTW#1mBH"
    "|RIfY_pOPMi$neoVy9u=b<puKoRTa*jJY@$$Bh`cYL|{~d3*{RC;@T1Ael<)~QQztNc?Kj|ZXs`D;<qC45SLe)vMp?qq=Lp9"
    "528e=f#YiWXY9!{=#fE>6`lCYKUE0!3O#}3>0m>>Bl;usCsWb|D(j?HPmaPO^5SK8$bBM}RGkyuH?w8~n9oZQX1p*zSr^IyW"
    "v>cWU3+!lY@0w-s;GG{i!H;Vf8+cHk_Y@H6l&Sv0mk`5dz9GouWv<?`q<NB`Y{RWXM5+5(-+i)q!m2qn5BU{ld6CT8sKydcr"
    "Dxp&;vJ5-!BDRaBz%@tTZz8iYF8(k$P?K<7mGIGf^x0lsi#TlNSF{rB*MAj5hkT*-tFh**xar|L-x=0N(q=KmmewC<XD@iif"
    "ON8!9mFA@NTa{|aoJQaNs`<S?&ziPTp^94rW+j4Oj~$;svr$Bu={vlgl_^!;p-leG$zzHkoqgAiH@_2>;^!Hiwh-^!9jG^ly"
    "uNK)tH*VLX(oTM^(Qi{>fZaC~4$)f%Ip&a0%MRQj-o}357}yY}49qR!=^mnBpXcW_0?g&L|<XLwPb7o{VnZayeNS<ffn*SzC"
    ")3A-S-i2@4j4yM`Al%?jV6pu+};HU-jQzrcKv&R{D!#MbJMS1~=A#XAW^;dsfxq7#Vv|A<`JlYX@pk|Ts(($e{)!su!vly@D"
    "khX>GCf=`yx@8Ys%%y`2))sH<@JF-=>(op2iu`y+>KHA(o{*FIui|pC%^19%c39gVrEYbR724{oQ<`}+-Nc5gX%?$S;;h58G"
    "y%Sl$p8iY?12dULeydmll}@c1LD}F8ODK);D3K=?l%<ErP4ABig46St?jI?or+5&T%jpehlKYWl*u^{0vvKWxrkWn%c7mjQW"
    "_XgE2gIh-o&70SD!59`oE7;20IqO}ZkA|^p#$)fygq1p4KcxYG~6*#!-BetxGX#|`^_<*TQ^;_9xOzEZZI#*>Ih)xj<)6F9A"
    "MLxYM=Q?N-C#Ch{picHjeRHp#3#Se`mD1`mcDE1)c>t^i0T_bPL8u)GP<!8FpXv43PZ$F(+QjJrgw>MwilRq=T#c;P_M1+E0"
    "E*K%RIgYaO}-&k#k3YlGSSZ#5NpqwG7jq-k^m$vknIkEd!)UFnf>!TjRvP$IGXF<!>+XG(!QjNNZw<*IV{Q)?P!qo1I5qYFm"
    "#VBk66gnW~g*I&&)6Sk^0&XJry`qKZN3;{isCKGOTytP_1U%&I$Anj#NWU0K6$37Nxw9o%4rmvqXqMHPZEaaG?XHC(P?=a>a"
    "NLG9--I9G`jl<90lEMX^;0jxpCgVxZB;3iLwn-;$dukNs4tuFX*!g$F^W>_?y<>9tj|+;f{z>Arq4EqYmNtYQT}m5?=S&WSm"
    "XOopWb4NQ$Qqg$ARV}~j>RBNKKY5pboWgY1tfmp(u8B&q=5t5%#11`M|LioSA3-Ebcot+!Fen;G;rBrN(>F$atq%Nl*F4^V2"
    "_K3=4z6VDBJVS=6{I=o*N)mJ{sp7xZz9okvB9G2G-X0tFb`WB}ywWG2)GD>^zGl<`eLIA6|Sc%^9<~hY6Xg&++@vMo>mqm-("
    "~XMJwW;1I8eL9bM?4-rQe3Mc`%1W6Nj)(2g*T{7#wxl)R}5b=H62NB#%6Mo&kHk-YKk=?`=i`@^Gzy~z+sej@$yi5m2rrWom"
    "6b+Gt>Qqi($miz#9ziyX)V21PqLFCf=iL)u6u6zPS+>(C)10LH=KY)Ruz~a?T`qRKG`b-N$Vb$d|@zj*kFK;|{Gc7k?ltQp5"
    "!dX|JP(Ql@D?`FeT(j!>tF;pGv|HNdF{RAh=#KBNz=%-mR4x9sD!bUfgsl@o7sU26iCR%%#71#O0aYYh)HgOmCRYRVDf{rxq"
    "68>wAMhsMlWGqe*tV+jFLBpp&NiLc<6E`|J#_6C)o!uK;y%%mbP9efv7NLY7aGcuVDpZ$?)Ld&H?Qs116@arEv*8|VsBa*V!"
    "v^{UB`Uv(ks^MUDGC8^9h~5Ox<)mI^F4}n6Ad6FjPOSxK`g#?797~=<lMx|0{n_m-kg@qR7jPIk#<|`J_K?32g|n#=t&L`AY"
    "8!!{emj8kPBGy^2>5vF4l#+hM~eiIpnDhHqux4SbT=`||Agq{@0q6JBa4FnW&KNCg%~qUkS&C_w5Xxj3?>xqAN-S7ptZ-zVS"
    "BwZi&cvAm9&z|Rb;Ayul=!pVJ}QXC^N$R@><j*IHVL|Qr3!}>ks+(rAUa(=G2nb&sfAzBWCD8%~nDsQ!J`Srfr(-K=BsNfT>"
    "thjUA=S%!$207*?LaU*LX$3Sv4-Fl<=~7nuiDi!ozZJZU)3*I)vg2kmzwAtJ*JI!{?mW{vrv#<r)+ha{`4(?F9V*6*s8I^AY"
    "|Xi-6RQ?knkV{WQiG7ddPBZS6==4X<l<LOGvkHdqZ`=*yETHFz>m!qYyhEySDnvJKfmTlVKh9nqITz6W&IVR;V-X?h#`ssf9"
    "kf1^R@hEXp7oi(|*u2&r^tn79%Wl(23le?*@n#rM-k*RB;I&B<c#-i2oc;{v?NcS9OW`Nw48JJ!Xj>axyRKy}<v>NO_HWdgu"
    "sE%bKchHq~_DcPKnr%@b}v)ih|FuA-9^BT8O5ctKPA_^f1WF#g-f(ut8|vE4}bHA>bkN3ImkI*MFF92Yly&Df1Xjh%)?jmvM"
    ";a9JnbqW_yNF7Vspr+gqJHi!yV{=P!Jcl3iJ1S_~CT^00q0nK-Qe8$?cl4tik)Bnp!86qTP^(_e>YIVK-{Rx@hk?*ex&xS{D"
    "FATlCX*%gK?2Q3CG0A_ZtEm0WR!yHBJJEEggcmcfAwCK}K>ukulZ*)+PtZLNV-GKyzO@kyBY+>EmHQJD{4C8dgeu$sr7^Xi^"
    "-sf$hX~7`u1|w|he$s?+G3-gb_ZbQ$oqsowfR_h7}JGnXI>KmyXaFVkZiT8P{dUZ_&K^YeWmh~VdZj_^wZNU?tAndfKgirNE"
    "8Z;YiOmk14G>*(5WkRrbDGlx&cUq3QHGN6bOoCLc0hIUVPaEe?W7B;HmKDv)^Di81zpE<mq~m$;ME^O-{M$WOA@p*EAov7y4"
    ">th2+vlEK}d^1k&Q&J<<A;BpzEiPB8LU+rht@BSV?g(g4o5<Gluf$l?#I<?RXHFjMT5Klz<!IHV7WZz6ZF%0Lzo=P5xN8wj#"
    "Q?RBubPGATQG5ajk{5-^9opDe+SQ@SlBV8iq+Yv$t$xHlmI@j<P^l@22mOJm|EWaR;$EFL0yRPq@Hlp+^$ZsKjZk#9=a_=V)"
    "$1W|Q3uV9Y<~$E`>ccdU6Jos6SB=y_xVT<0klCETr6U<_C{hA)lM`OXg3NpWo{-)kvdVC1cZ#K9l|ds92}^WqWqu4setI|tF"
    "2Km2U$6J?%w83u%aeWw(biQBZ(ZHKip<Kq`ehg1A$Eoj2@c+*Fwsuq&p3BLiv8s(9N`T<)w4l@F_n6fn3B%$e_Hrsn-QO);n"
    "-=Xu1N&s8)0Gtg-~7%&Z?X6LmV?ng~oy$j_(Hox{0EIq5vY;y~?{^AaERhLV;{>Q*7%7=lQ@^>0A8q@)ZvsPT=n)9<Q$zW_z"
    "&<K9L&_Of_Lh3{N2)mu|@IX$rU_qk9;C$p9?IwOn>SJ?G}e0iNb}qz_4MZOw~?9UUY>Z1=Atv$L*#1*^p@MNtVbD>JfgDBMH"
    ";kmGvqb%P7OS}iv=`Id77)9Di4r_j+GXc58MpqJ>F2`b4KWUBx{#F*$7iq}=m0*O!}x=GVAkWaWFPx2EH;-R4|mzh=hlarqW"
    ";5VeG+z`HnJG!}e49LY!{yoCIaB+D{Sa=Hxn5;*h=!8LWj~iShe!v=T9FU2|#o$!lCpnD@M(1Cz7YcWQqrSY-w9-%-P45V5i"
    "di6ukKxqcbVhE}Cj6#hh-rVce5-Jhr{BYic1NYVG9z~_d9GcMnF)-##j~j`CLHI}u51+=+Gf3q;4$7s`hkJ~hqRC|isIR3f{"
    "R>G8C>`#f&*f?7IT}%rH3h72!6=?L6#IGPdtB^8uocPiH`}=jPeLr_^J!{tvI|_k`vMef;PzN+T{`KqR*%1?NKxUxl97l&>t"
    "t2Jf5WPg-j35mjL}}PvL+WCoc4~k7N*pq2G2RqsY@Z&>;`zhDYR+(6ZjVt)7Iy!IRZz0XMz{oC_UG?u=wcXFpgYo$_sL&~f<"
    "+_8pLQ9ylAZr-AK3I%sdnn>-HR1)JHhlH6}MU5*|kY{^hzNYRG#A)4?TIdlZQo+nWq>xntSv7TDC`<3%9-g24|tx5$}ug@j%"
    "`BY0BXPD3KyvtEOZ)>ujRyj$|c&`7-cjx1Cvu_@J{}E*3>g8qx`kv!)8ZE>?!6I;HKK^H0ZT-~@L1KOhO$?hU_4=#ga$b<ls"
    "taJBU$njra)&5*!if4`xP8kPM($na*q;N{CGRLRk$t=%pTkGVGG~}Of-}9l<xKFIV(Biu;X*xJcw~S}j@c)t|2%4Psdf^TU7"
    "A)QaJ^Qho|bl34KjVR`Pa>NNOE~zw|!FcXkcZ;UCMS;ad_N5K{;P5za7p0SLqGvTk5A!RTQO@VF}_)fUI$;Q=Bc(!Z!;BM%E"
    "E#T%{i#kUc8^9BwOG4JJE*`%|&TF05vGNsJbT$FL{2=X*Ti3Bkz%)#LCPFY|tJ&jceMh%_`!^LXpUNF!~AG@OK$z&YlM<5$W"
    "H?%5`F>l$x?=cX!e$UP+FG%_Ixq;oyHO+5!qR~<Kfv-#IecW8bJ{G^G#cB8Qx?T&TiQC%R9{Pp6}+evFEy}``R(p$dCMO!*v"
    "()aRjON+DRbQfV7RQkD_6vM0w!(L}NV=-zOylEe|>t+MWaV$y`RUUb2cLD(8fh%sSfWqPDc_S93%b`6I!FQTJ6r6vrq<sc*G"
    "_QBvXlHJ_6($xvJQv)m0MB8)G!jmlM&IZn#Z{21kJE|%)LmU;8ImaW^)#NK>JrqomlbEM^MyVrQ6OCxZjSVUbWOh1zbWmBxg"
    "fe4RQOI0@brh0*OBVlryyJNfd(Sb6&5J{&=(2f`mOd(Mw4JoZ|;FAZ?DKdcAbI;C*3@R|AkhM7>fh7N>Xu@g<Jt0MJs}NtEG"
    "imwB#Lti(bi}hwBsXX9X=-LmN6uqNbZK3j3lpOES5da%ek9q7oncV=XUbkXTxD`odLgpDP<_6uGK=nX6XU4C-M&P#g5y0DQv"
    "i(Y`w#GwxK^OFYjKA9s)tY6O4n@BDeET0=6{<@K>f+vdRYxkss<gX-)#iMiwtT)%>CNk;S*R))4JuF(cv$om8DlDZD)ITY<|"
    "A)3LxzX9BtY`$r_D8p(-J|yV$%XmMEN1U#VF@D(INR!ua%|j#07EYFG^p7Ugc!%2SLUPJU-gE@BN?HCgQgscPYaeewD&vOvz"
    "x1y$LPX)uyl7H94}cUOUV2|G_@UU55B~bdX0y<RhXoPnb6zm^O4N027MccQ=5{c`4~;+yT@ZnmEtXH*0%!3XGn@0%oCQKwTV"
    "vu@@zcs0vPipke!rHLc4_-dQu<rVeMarXmAngaFw_+yy9I@hgMxj$At4Qf5{DCsEGXGOnMyC^Q;i&BKeWIPc=8SkqAKm>s$-"
    "SP;~n<c7J}8?iTIv~NHW`~%tDh6+Zgg3O*e}c>Uxbcl1szHAlG3=ZO)oP@eQg(MQO%4xx`yBz=)Tmg|NyqOC)LzyKAg}r=;@"
    "UU;qw1bBjFBGh8{-Ey5T~X8H2WzC*_C9WJP_w382h_?)i+x`uy0yLlb4LYnbTeNbNXVJb)tb~AY#B~+vuhjR>vrmU;o0>ef_"
    "e^COTu-Mv2%XY68JwcB4a}He3PQSckiXj*_QO#v7;4LJux=dWLFFDdtMrv<kJ}aR=Xtq89_a`WjR{)3}Osas0$h5q7gXw`CB"
    "JyBOw&^MEtqA#lh9t<MV{v<=sW_J%)gFH3t9_?#q`FdX>{{5{S8@;;Ep@s-kK}*Q*e|#ZiRnL6(Lmfp{&*fkS3?-GT2%6>+}"
    "4BBx5()mseS~>V$s;Nrc?{ls1&nIjV7h?j6)3!1C7WCxz<(8Q0E${dDPeZGqF<r06|F5MH?Rz&>3;TC8h`otsUIGG8B0wy&w"
    "<US<Te%n5i?sl(FVy<}xrB_uDcGUxYp{BB_!cWNh_8pX!X%2(UDeHu}6fz@2@^kO3~U;xdls`2RH0OybMIEeFrubl_ZcrZXj"
    "S`}^Iw$$U&I-8bIBBYV4tdRG`i3PEh}G7$1P=%|=aeGFt!KN;DEll>_2HM9DVoc%@=F}#?ua`7wX2qO8q)lJAlfZr;4^%Q5j"
    "=e85O1L{n`-j1u{uhb_akhpe$G%YFOJ~OYrX^K}LiHkqwe_~E^^d*N5>@rVhUs5t^s(Bic3TJWVX#OgeNt0e;l|g<PkUa0lv"
    "CPF;i6i*3661iggydTUSs_GDV?`1iSU4o*4|F7p46b7?k(k1mY?rs7Rj_y2#|TS1S6z_$SWB2ng>uiDy(TZ;bv!cJnVoQ9^E"
    "(~cm^D|*7#a;vHqP@f#ED!B#6gRbnh;hQN=8a0Ss`Bnuu6$^(YZo<6%ud-xSF<AA+up6C>7Gs38F$&h{x|JworkL#{!`lDVG"
    "Lvsw<K8<XmnOqAN-ld{s#B4eD@|kq=nho`kf>2dQP0h(&x|TRVhnZLQ|P9YNZPx3<g{X(7*L`ACRM?CLv*Ot7$F+;+r&z?#b"
    "$xv{6d7!@ia-$xlq{R@M61l$~5(WlH)IJYpe0f+3z-w}qnd<@$dTJ@lE9yt(nhvH^Pj$=nNvYJ&XlN+gxe8`Nv08EY-(ukUT"
    "(~J=2bp-#F!)<wA3KJ=Z%MT!hxO-4!2gh;Ht$9#{+B3rO)}2as3>|SVyEnwU{L@$yi(>+2j##R9xnXCG=r;M&Uyol+$jym8`"
    "NbF`Yp<n}FP9tk)v=p78Q1>!{+%akb6Z%2WiEAgeh+Ah$ePu>xKE9jQg~z_yda)fFB)eUNX;xk+#GKpsBH5kCczZXrbv4r`="
    "V%DWtFe&k<RPzg7*MFLY;`0eu~b?h+IE9K$6lIu~GwZj|&2?uA@u|4}3J<s3m6<p_^~07WrK`8vyacAaj#0=Aefog(_3<lYY"
    "xFMN)?UxFDI&;6CpVY!a(Eg@l}IMUr)qiLf2ujgu3&WT613;@j{sBI^`)fUA<>ik>MNf7isW@&l;?2cPu1kfvHDjs=V2!h4B"
    "qsn>*T!Szzfz}|=^i3>n0xzGrpb#E5S{*@oQ?p%U1_3HQ2Std^_aW1Qz4{I&m61NvwK@s764=CxkRv{(QSj4!5ylF&(i%9WQ"
    "WhpJf;@YZ!kYvS~1E@{sV#tIRoTz5KxN6gVDj+c4Djx=#&F)tL0kJ@?*2ppCjw-<KmZ{V#Y0pa8SBA8H(>OOnY|zBoSq1p$v"
    "v|Mql2J;<8^%@WyV3#WCBwN0T~Y48WZsZkoB6W$gY&mVrZ{sF&a8h~P+^8$=cnF|rh;DpfNNcgSD1)2uk7C3-P6bxe9%!k$q"
    "m3;4UU`ZhN)&_5t`3Qug6!utjlw&sytbko2v&w$aeAu&<qE+@sYCM%`x9alOBh-{XvzocE}}lwR5p@6VUT)G4?Uvp+B+%3Zp"
    "*bwZ*bCkFZTE?Z>AKwQwBr(`;?(SFAVMlg~F7B-v9)cWHzkAp=`in_xAJ9NmJAtY^_stq=l(NZegd&R$-JSv+aMSRc_yGr`E"
    "|q=!CM7EDb)7_KE6%P@^o<bDz22TASpQPiOV*by4|c#sSv88~pZ#Tn$kYmUiC8O~x@$@;#TZ?Q*j8v75LhvQ@U`F4os0$yF_"
    "ZPS&%ocOcfO=EMkjY7t_f9{@}897mZEO|_<8F3$%+J9>tSFPZAH1-Eu_|-t7)kdbM_d{<e6^2Q9qKEsLhz<d_I95EGpJJo<V"
    "AMu<{s&VXiUf=srnj-Yut~zh@W#2DbN5k02>vU}ixbBhY9_j9#kb*K-Kn?(T(N3~`L4+uu8<21|Lka?3IulQq{7$jaY!&FdT"
    "vF39BA%aZ8aTnBENdhX8Z0nq8&4@WQ7^KZslfP`F4OW_Lamb7}_g9N|_bBbV5aL)=se6+lX=Pmh2^O8!U}EF3==D<!c}(f;s"
    "P5TmzmBp6y@SEBrwua$T+=F-X!<rgH&u0c|IIvh(yUT?Rh1xDOX*rn4naI3Yr{5DnQ{s%_1>^*WuWfmir|DtsbgJ_+DkAh?r"
    "oY@wT|(jiDLWch)$e#(xW<^6ZP*YM8Xpaz&AG=J#<B>2@)FR^%MV+BmSPOJ8PcFddjJMZO2qV(N85@H(y_>A3QLQplTMY)J~"
    "6&sq{Sw3yNG2s2>TlkE$7kRHN%JWL0{$LnLo5hsGa>?Kp7jF90*Iaf&TN2z9tX0xVSv^U~aR)5xulV-en5PJ|!4|Z(OOw@cI"
    "C`t``W4GCov^XSnL4ox#o$rjKI<9RNLk)lEHrb^VrGHMTGLy+u-dEa{G7b41EnmBz`aZX*frYxuvGRwJh8lTfUu3Yz18@Uyo"
    "K!}LY0#2Z!|1DZ}R{}_J>ww`UT^u`uHg*S}$S=d#NkBc_}2!N7k`Xi~smOMe&ysV~ps5sCmAMAF2M@Wy?24X48^nI~dNEO?f"
    "sj9INpM!wRvu+L3u1s?XaJ+T9XfcIVsw>T~~{)?VUyVF$*Qv>)QUjeULX-$3%xwhsFjbmetbSvKE=hLF2|tYYSSc3#dZOy#c"
    "c<D>YB-fLJUZ_?s>6h9I)aBCj3<-S@?K@m237dt*|ud--M`H6=Mc>C?ITEitqY|pp4I%vRVdUx*Mq~G@IV?5jW>EfZqUfou("
    "GFb_W#OnAS_kGNch|FF0h&XD#^9&2}zA>SeZ|w4G)ve$6lD5{fWs~)62|GCcFRvb50rDP)^qW#pzwvGS)Vn_%xt!!ozqxZk2"
    "M<lq$Y|Eo14i$rmVSXPv6$@|N_*GhS&J3m+<Le-pJ;@|@(knh$A&W>=LuZHy<gJay~>(}IBzgjnoDk#ah%-wi^6*(32c`*e`"
    ")bS#E%?V&19Md*$azF2HT`#UkneG&A5?D<L=+>{WCo1VD6>ia%a;VpeT}oZJ*In?@?vB+%+r|jc?7A-wW^I^3&Yky1?iUg+_"
    "m^hE`eNK^<P(dNw65`{s%DFSJmzxl(Tm%KG_nW;w?3JY24^iw4vQ_bySh$9rc0xY<Rb35Bs;SD)n8>x0{M@m>(}B4FD0e5nN"
    "F*i5jNqYC^(XC@;|x6mrt5V~=Q;&ZBZlMAQ;3)!Z=Q$Fz&5J^_K;|wdGfB%ZhnQ6ygE8#^<*WQ<?bEOxxaQS~j&He4DeR~Q`"
    "l3%CaHO#7WKtVtD@!-&*3CWbG8puP;(K{313iVK<z^A7-$z_&uQogViP4_)*L<oJzi1uUG|4^d6SKz#)?4GpsIKguUvA?1M0"
    "E9b-F`_N_Y~wkk$oXJs)1&4aMsx@p+2#;K#9*#eH616-JIhs!T8O(--v*gO#VApCawftM68c!4OPgy>iMEr&)ml;w>y$ABZx"
    "f;+;4)VB;9#DmV}S>=Rt6^Oo0Cc7WMQHk3<q><#jmB<fLo9=rZoQwBrp?jPpZHA)8m>lacD&Tw??S7L%*3Utb*SE#g(j#GxI"
    "8Xxsxw%nOt3p2>?Gj3SuFj$;?t|@;;<bsj&r0k&vZ-B=M3uCc8dVD=+momYJi&uP#$0nPVK3SEAp4q<WxdiJFhSr%MGV71sF"
    "hH{<x~Bis6^pVzD7TR&e;ccouHuy~jlg{6O|Zvz0#HJngx|6<E$oy(cw6v9-3saOx+h>g=Ki<h2H(OQYt1IDQ_iuNHOcDyW="
    "mKcx%<{uLb*s{^T))?!u$cMl$>@-62%V>%cOP5+z-v0zdd$D?Vc@eVfCIg>eaY#(yHhdnga?~pUdAp=}9w#N}0#bxnXR6LKL"
    "-RtR_8?>67s;$4QCBWL2)RVINpay*W1lzcHBp@6e2$w!o>6l4?fpUm?;QEWnQw$b8sxpZ=^8JUE3Vrk;t3Kj16OI;(FC=2yx"
    "TagNVOMA<{9buJ*511@rdTi1;CmvEczbTXj!yQ^6+HEpIkeM9R%1(ts8FSvciwiFg!<K%_p`JNxg{~=4^N1oR=CVo*ZL>Nbo"
    "f2C>04FBSmUR@M}_`BN2Asv>SILHB2s^r+V(%LoiQBo8*vTW^g*SdKjNzEWsfA#KO)F#h_}z)t@ATdip+#LG6WEihH!ha}y7"
    "R`(8Ed6)iZ^WSE8)<QG@N^nBAsYM2J3HdMp3(s{TNc3c&?odiElE}pD}?<0!iF&`5gSmn_*L{<Gg!e*Xd9pj^1202OB_kHmq"
    "3%cy6FR4LjNmbx?saj93ID945nR0#4XA|29+NnpMz2e*dVKgf(Qw{Uj!((fQ_*WgY$4D;GTW^%y;eLto*QcEZ*b%dcS41B%2"
    "5aG=ILY(nA1Jt4aga${0+NaZxnj-u%NQilD7!>vzXX8}k_w~TqG|Z7YLBCiVxX)LGnjyVR3I&4-~CTt+1>6p8vv;YtRM)Hb8"
    "QzXcl#CM%95;`WNZZ`3TDoYU|s+cq|2=(C$b*Z#%0Zqa~z{s5(^M}&?&46{HD^VeA*XD2=0kwE_lun0`+U)ed^GdTEV_mhv_"
    "Uaj~^4y$AmK)w>6L+sm`dCM<UZ)DVH}*V}%lQ+1bwrEsn~j{l=XV`Ny}D+HyOxav?@d7vvFx^M=)*fK}wQ!73arwefhNuky6"
    "uo}_RA7vCrIDB?vOVTF@JIBx}5;GT(Gx|af{flt3%;UrYdWx;{ju@7A>a1sztwNw*+9}vnmnebMkWM#r>e%-_Zet)n9{uIGG"
    "Tj1otZD+6rPR@+pV=;bS$zriW8ShMjHT^8`-NN0Q@UfPX0h)gk@cjGKLot6#G?;*;j+Fj(^Z&*x;p+9_PP=w&?WB9T^`lGDz"
    "QJg<l~+l3Tuz-GrW|GcHQZTDvs{sX4LdBHYx_4b*8U{+Pu$BtIA#T5^;w3=?Z&L;XF-_GM10=YXn>Fv<?l8KcUN3!+=e@ZNM"
    "rpskQ^@S{%;_x{R!mu-oZaII(HiBq)OK-0O_K0^JpeJ8H&Y-<%cdOyV7IMe!p-`W9bwg&%XP_@5|UYj0^gxi3O&!lN*=x4r?"
    "*#yd<DLjsweHqhT^$uM2oLr}VzDVodRR*!pyuza_6@22Rd5>@VE#lMKI4scrbAQv3_0!lA7vxFgm^=O{>!=QNL}EO1*Dq9FZ"
    "4b$yT+{B6=gB%Gf8F1Rxe8@MA*NESBX+DgeXB;)rJ6Og|JPAZ5B>B9nEFGCPyO*oxDW2|s8|6J?<vu-IOuGPW<)9&HbgZ!!t"
    "#DS`DZ*W#)&wl&G>A!BE986Pt<ch;rQ(P(6j($0%vjOVjv)^`&R$cC7O4SmM2!}a0g&<MxaFv0e)fbW61`<>IOC&|3`)`oko"
    "~71J-)s7!<r}J6zMWJ_nWh^n>bTP#1;427usA5l*I#V7R!t!=mDVgfVI$}AiKmtob^fn(t`s^+9j7HiCvlLxEp*P{(^9t(za"
    "RGcJ0nPEDzwN2r*Nr`&~E!<ec#$xQaT&TI$8UU3gg8dn*Hm!L|1C$kFRrH_=j``7J#@|RizN3J;MInspg$Bg>ng2y8yrk9yY"
    "3dt2p4EXs7%?k_EE++L;H&=YxcMYzzpF_W-z5!^Xtm_bmYX!)=TZVS52s?{8zKsH&?s?|ax7GFrx}PS@cmCT1$5s!UQves60"
    "E5_Fk!pC!eMB&jT=q2-;@gZZK>TR!a+8kZGrIbx*DJ2)6*Md6?xxu3kP-isIU7=hIet9R?ao6liZ&X3|JB=4Ph29>!Y8m<+y"
    "usYHCoDW&f<R-)qnAyf+y=Yp898Qo>QfR$h28Awc_`GIeVp?XY@-Hj2p{)q{A3)mDql0fBVr9~_LwagjKsz*->*#ZN66bUf*"
    "MDWMSVL=#CzOu4TL1(?%_v2LBN~~*l0+(T6-61LkPOaFw-N}C7%8r_^9DGqAbg8dV={J{0l+;-LHOoq*%5dIY-+6{48RV(%o"
    "0YR(EUn6d`gWGFSP|6)6|6Juwf($4|**(7;HgEi-8Ox&h{7|E5a6BdA9Ium~v}DNTRw?-QSrYJKUO(l!4l!X}+<DpIH%l;=?"
    "}NwO|>g`Zk1gB7N*Q4Sv?_2+4fOdWz(;S`y++JAJ<eXC3y0)${qpR~tf&oZOTcP!J(8p^*bjZ3yua&MR9m;SgT5wIdYTUnFG"
    "fS~_R`Yk_UF{u6|~bl&nJ6KID}gg-vAG+zXUQMmhAP{4*GII~+xzs;4^AtfDSDiuV*GJUNn!1ta7QGgFDDK5}y_KX$9=QK{y"
    ")zylE<$R>pv!d{#C7rI8vY^n4pQC9=eijs3b(&=OmBWHUyN{;wyk<qgj+I86gOY*<RDzs)ttdP;&?x#U78EE40M{KTW<jBqC"
    "-H6I=d~6TT63Cz<g}vD`m)q1D+*eV!G?lb;B6>;_Y_2-g<s(**m?onF&cGK3!>1vxD1Mi_2pU2<Y)3|@xr>}H!^dgPyIOK0a"
    "HS%->CEaN{^c<raZMmp?f*=TZRVKn}!?{seHBdv1kg#kn$pBu~TX>(<h!pqn*#9m@6g<(X-8SB(DG+dlI8Tiu!S>x}kW=#-Q"
    "W|Qn)mQcT?@*c51@Igqj0y8j*;Oc!h35ojVl`Kh1bWv=?+PQ9sW>RZQH=7JepD3k8OmDE&-jN#|$A`|ho}e!dYvJV5pPQ%O3"
    "y)&1)u?2%~m{FRuM#B%)T4G81EoBg~-&LR}vUvd2YVsUaxn>_jbzbq<>cnI=4FdmQ~%pXmA9*MItBu=@^VQK#90`+w~f14K%"
    "tUDDcnQ7u_0RhikvYY>K{j{32;l$0XoLgspn)v{iEcl47K4x0R=;X#6Ufj#mCK~8kAG1>7*I*9G{9d3^I64yW6_qkVBAaunD"
    "zK7d>zb)jVonO~SP>(h!iy^GXZ+U%6-G{-{Z)ZQ<O>fWU_{Q&s%XZ#I)&gi1M_V#m+WKjSUQTX_E4I8a$^rKddTB$io^MLuu"
    "fKCAO&E(x&5YU(SGy)dB6Fffc<7Bj(N7be~%=a=Z6lVwbtWzy-@qj?^gRw8cx=~$7;VBYQNtYzK01;#eTD#yP-Cb@_v&tMli"
    "4X4nM=s|Jd24dgYD=<Gwi*2@Tf!W<F?L=SF|n@9pvq;ZZ0bc-as@{(WRr%@8ZRB2D_U`jXa3_PADSw>_>o9$0!J#Z7R1-uiC"
    "PtTLMN63%|}Txlz|MAWV&VJdFt5#H-plA2!G!iPbsv;E<v=9ONTWCOOyN@wD~He0~Ggq_j^lep_x3;1E#4==(bFYIHBJI6{!"
    "etp~Leoi%NC41shaMyZUc}sxv^yiOyTRKyK>(F?$_rbprDKEA+#A1IUF=Fd2;Lvz;2owKcq;T&ki_P8dhKZF4qej%;ix$(t^"
    "Nf^AAiWaexx40LvGMMg7^MWa=MoWAzK5+We@O{9%xCbUx`?_CEva%$A*?-P^Oa;*di0^y)9x3XZZ&@v*4y@HST0j{n4P($Pb"
    "ELE5-p!U$(w+i<nXyl9+TY$1b4<bjx)|-P)*s09Gp!5M7G;R{;pP02xm`>RIw3U(9X4}t{Gxh=hO3g6c?cfc)#Bt??23yGx5"
    "GDC5nA*WRUigxsH1&Qwm1q%HS_-3e{LGgHt$Lz_2w!O@>&p3QFy#R~n~^o2$mOTAIfjK*iQF$B<B}i$|Ced3yqZgpC=`;l~J"
    "+%vb6_Ctth52_(4d7aNPVI@%hUO%9#^ky^=sK+NoprG33icU=MJYdk%xsMXvnq8_z`cY{_Mv|#JmxUBrNsQpU^vwP|btFlr}"
    "Y$330we2x#t077csTR=nAHv#<cv6X#A2EU(Y!MS%5%&KR6OSRfR2WQOr+%T#@+Y1NK(-ZDnQBsjxbZt1G)Wkj?xP6*m+<bg#"
    "0lFwz%A)rVx8^}jp9y3**vO=X6@_rBRNARO;S0GT|3Iq+i3GiH;Q!9s<|(4cz1sLCO*g;Mr|O+K9FPZdM{GIdJ84+{D{`=CE"
    "GU<bE2oV4D%{hcdRaxMGI9iN90H>K3a4$X-&7e`Q+{8<`|_KFMN42I>VK6?ZDz;+!^Kl_;Mz#`JZ4p3A6xP+X7&Xourr{Dq;"
    "s{x!Y1iY!C{=G&W>cVs$vq!%Jud3L~kLJMJJjowJ~l<BGVE9b;6#U?r%tLpf2GD={CMB|TUh(f+U;!|ZUP6++z(mXS*01WIH"
    "JRX<qaEK;}Z1+iub3;4^$FYcUFaYPGBBVk!Y+LIGH77;1mfo$D!wG(EK(fM;ko~c#}vu=N@X;aOWR#-M{UTKf3iaITtAF;kq"
    "eMnsZe;%=1ZdKNZ(Q3MZZ5qsWS_ec~#gwi-i|RI-_boo~!`$A&6&bA5`bubNj<!_$VH~AY)#q_d3mA@;R6VU+UzL=M>N3*<?"
    "`f*EOGWAt%d@6|TtX~~oBNrMx8YN|A>Sou#1bXUI9`_=gk_vb@Ch}UdnO1zZCXeV<Wq*?5ySW(3Ckk~DH&ykh8gRJF1|j*+~"
    "qB~B{wmxhZU{~%oaq6Lx2?c$s)}292XQzf>?1G=5lT@;52Xcs|A3;B}q#CHEenX&d|4cX7LiZW!Rrellj;LTb6dvrJaa0z`b"
    "CpXt|=M<YIZ?IaXw%!~eB+9q>^U-+%5dm);Xd=v6w>dzUVVpfmv$0V#q=Q9+6*f)o`{5Rf7upomlf0qH{My@ZfL0wkpOdUv^"
    "-|GX)?vv&ugKlQJ_pZobhW@q<yXQ#Y*<@?@a)&V*1{4{l&8bpKNuTsq;BXFLqU9PQaQopCvkh`nLB8ZK#Lo?f=g^QkR4y8Em"
    "N*s35ldo!S<x}PmxRp^EWrt9BzJQChy6bjg%6!E$2E8hvI~(j%S%@h!=pn}`1#w(fl{7rrZnf|!6QMZPb2ar2M@{~VVvb~U`"
    "EjzS2)AE@-ePwY+54)BTjx2fSD|oFVvF3ukD?EJ%9s^dn@^b}C+Qk(yl3qoEUTSRjB|D_m3+$dbaLx7F$=^&r%b-HNX)erU="
    "=@l*z24I!cLEPNEnTB3-oOjm9tLhu@}iM&J|V(3O#;7(%A`eEELVb$vD>A0gJ;ut-r^%_G$}*c;u2~Iv4x0JQB*mHIH~J=on"
    "IPq&5;GSF%BLk{__uE+LXX*MX#k3=sJ~q@$YvW2E9+jsa9xD+<EKj=k=~vt0>vmG<ap(^5I@@#W)uJ4^C4lv(C6zZBV!?A|F"
    "N(2j7@+JrJZq<2nvyNhH`>VaBtM)a_Dig%|*6(w+zhJEu-zz<+!apktxyvkZ|30vs(xmM?dPFCs*N;=bi{|`>Wabi<-InOr$"
    "5dv&0wy8ODYVhsiw4Tlwtdd`(2@JFCu@?~`2d=B=o?X^%&sI{LG53YXT~m3L7-=4Tfs0vCn!3fZfd`J776sbL8MwUCszjY3E"
    "C4|n+9lOfHcas_Z8kRLjd$=Zl`D1O#O;EP6VT4m*zg!5)L>L1%T7Gw=)xplpgBd_(9Kmj7yk*WZ&eM|NCTlVRXdIo?Smcq@b"
    "w+5fzR_pfoGj}B(J&)j-0=8w9*C%(Ht)StJgL?2Iuem+90w5PN@3zH0P?t8R%CoeJZ`kD?*ANpuHqAlh8<LnoDBeFQ|p=E|t"
    "r004)lpl*dDIl9NRw=S+6UGSQ5qFf>dWo2Me*z%qx&3AEfT2Opn7Ldolp__mS=7e3ix_(WWU!wz%)BYq{_VFPGW{3xe?|9g+"
    "{>rn7dILhl$>(0{DL1Vx<NjZQUm#M^h{KdhONkAyGB#`SxYNi&up(fS>y%Z$kqHDb6=p_N&kM(u9wEhv=@5f&n44#`{yGDVi"
    "l4>W1BTi#EcTyvX`~TMbPuDzpwhSQx(QA~9`l9lnkg9=X@j+F+fG@;(b%%REw(zo&c2kxRp3!JOUDB}-?BQ6ivE@InaX|6N$"
    "GA{k@eq_u^^XK)!e$M+B+IA)RCJZpXtGfrgq=jaMt7tpwS??ID#->xEJp1;U=dY+!r2-ORs*f#53o}zC%ITdJ=<!$2=pmxIw"
    "!ufjM7L!2UNgHj;sYi-&3>s%UX)?B=i6&%<#W8|JyZBFk4>XX<r-yhKB-rFsb?@6pJMpFeARQ)2qQZ#7oLMxf-ZS@X@6muKH"
    "6)wakyHl`O(u+v`WgtzXKc3Ka2lLz^4M2k;)28L;{dGk}4*EF%%T0VokIly1#{jXI|a0iM96ZBWmBKpS*YkS7l!I%N*fDpE5"
    "E-Sa^I9{(QN<5fbkLET>k1)=|k`QgY|e(+>fXee*Eku;nv+%m92VzrL%74JL73wtV&a0k!WDg06$ev0a6I)?pimV<5fMwzzx"
    "_^$WA)99aj5DwD__Hlm{ihw|u?)~wBE3sL{xrt}jy&CX{nOZQ%O{zcjTxnxa*F#M6>8jM9<l+AJX(T`9iK}W`QXS+zU-phhk"
    "I+yEaHGECl4B2YtV)}>fuiMgyQRW7+GnU{%`~rut9TBrH{4Tgp>jP#!P&g*>&G!&7Ja0vRR0bW*s1JYQ>q^#S#lRi^%a-|8`"
    "Z(P%0jE$PRYacE4kiJXc-HpsE*_nVg0{;B-N63adrhH*AFAjn@Ty+(x_|=j31%gdGr+|(&PS9uT=W<a+*2y>gUbvuMAZHhr0"
    "qbSFrU+1Gh>mSd@`a&6T^<LhutUAJNNKrpN|`7v(EV!5A#tNBI?Q0A+S~i<fl8MPn&#tzNN8Vvo?*X#3!@v<jU5rjO%$xWTW"
    "LW80WJy2aDsdrHV|QT)ogkL&}M^vqem*$&rtttj=iIuq6L*&S#%M=O1HIo*<e{R=Us!^!mjhSIJO#F<O|b6=c~FDObnx9Szi"
    "3^`CjPZl5S#ag0gn!~uEWsD)O#*6+&Uoh(~Q}UHd<<;DZDH5K&#jBao(JDCGk~Uf$#Fq43<^6YQ_4CfqM@o<EwyU0^+Nk7Xl"
    "rspF();$$c4!Gdn3mHfx~LOoDOuWS%{@zmNr@pu<Jj%Z%=iwQK>D?eiVX;MDL)|#=P3Hh{!wawUzOtM>$-e)Dn73`>-yI{Io"
    "Tf}6DnucXeIFblUz~ki~o!(-ByQZnv=t31>0SzcuKKY57%6&Ma>@8_e*)Sy=j%Nc-#{HObC_Dldo{+duH+aTE4<m(-~Z}l&)"
    "0P1T<+SUEvnlpSaCQx-yo>|KfUT=?b66-#hjJk1fB$@i+Z6MoIZSl{5%Fxow<kW;%Y4@bO|m__dmTyQzjZD4pl5uRkc|-sXn"
    "YZhXS*#|JAI#BOUMvdk&!n9?h+6GHVsVzPjH81U8ABva1apC)O<>X8psCToGBL^D#QdsZKh$~0)eQK7<S;|Y)=&xaCfp(~?G"
    "eyTN)!C1m1ha1-L)0C#$B-+7E*r03dEqj|Z#fqoFXn92IVI@G^6eoJ}1M2;n15i?Zu)X6M*JfZl2!uFTSeysS`B{#&;L}AAn"
    "x`<1pq!YF#q!$E{4G2$E6k%eqkkv51-O(NbW^gq8>VNfZA_9)i(bPv+)ObSrCnM-P{@g-FANs0?h~}D*8E?R3iIR6uYZ{-Xx"
    "zV2(UgpB+|A<fg!m6HVl~VTOj|sU)%>VBJGWvriS`ajh?$&TcaSAVJh~>@K6;6hnkRYA|4xkt5+3TjW)$DS{As*2r*vIV2S>"
    "Wjul!5b|E6?Z+N%X!uk=XY1s;OkG0Y)PqGRFqf^AarJccAbg2a_D<;pJ_i}E&=_Z+OnsFEwTuiN+;0@{2<KWBqMx*{ESB!@-"
    "M=A%{|zwsc?k{NqoZYzluC3E>_O3}&?il$Hp$27E$x#V<R{R1z#k2rX*DEr#N(hiqu35|Jfce_io)U@1rRkfGQX)gx^49wP!"
    "9adwLai6?AgXYpDdGD>Ixx`{&l$V~MT$(6vqrEhjM#`6ZJL!%8noAO;KFswt?C^fvr7>hrpTmu=l$zJupP8^yC<<!OfT>}8j"
    "237VRUEFsp?$Te3&3eHnhg$SJ^U)@SCw&xHOuO-{UZA>J3Fj#x6+=yLB`=F8W!6h3Cvixv$-+TRTt1sl-zxTwB*jF=q#Dqp;"
    "*yQ_p<Sj4&vy3HZS%=w<pw-DqHsu=jTd7i+|4_f3A3!2Vj9#K4u-r*mlm*9H(gOK?+B39A|X#YD#rDg)J2A1yyWN&FZtCpSq"
    "W4&b+>{KOfDpWFH%&>|=)?y;&Xp@88E{722BLa*1@KRm4WJzcd?LM>~C&VHGZV(P=Z>cjD~!PFv`ALQYI9Un&Jzy{~&ZxwJ6"
    "W-a*U3nl{SGrESc&yQq=FrA>PML52?tbkg`>=6APG=j4-{n-$QaLr1;IB=Jtp`jDymQ_DKJ<jpMhXN+1Zc~zeJgadudrEz>8"
    "b0hm$+5fS9<?p+zy-6gK^Hf%>j)LTI@EUtEvFP5>VbmX^?iV++^JBhg;XtG6aJNK!Aq43c3dO<#yNUOKszN%Y`&xbdFgu1cs"
    "lQJs_ar)if2`yFGz-9SU(117o2r^4eAb|9d|GI3W6GM(B^!X=q(Rs!0g;g6zr^q&thKW>w~dxWT$@gkY8N@_{c*A#Btqhi|G"
    "n*Z-6l=hU2<}VZdIkZ-1A9q8_z{bf3g*8ro6p;rC$11zWVQ#uihflp*EckrGzFNwVZP#Hp`M0x&3WTIOAt7Nk+TvDmZN(5I)"
    "<ya&Gl$#=WfPcs&dCNbxRi)HSJyu^UYop=6PTnOpgNN@v-ApT+1)J9TLNi>0|CW&of>pVO$X+<4R66r-GQr?e?Pm+xwnWXP;"
    "&h(<d7MLESklfT2ABkIXJ{4BDDtb$~R-7kMf2PukDL;1^@r)(_akY}oW<xX`u1wsonhxYErq<3leWT?>H4)S>XpfT39n0xeI"
    "jwL;6$7E%gCdg`0*@mmN%R96C{%e>2``G23;U;zm+G8#3?DBtOgh&mE8s$CV6*Tc*761Q~ivJ%4B0w@d)0m>2UYUfDOB|ic!"
    "DIu@Qu#4mkKHjQfSRjyen%zvIp=Q<V~4she7UoC=vx-K4qx$P2okxD(TC1*-AyL~{0b*^Z#$_Q^{c9o|Cc&h<coVu-DHG}P3"
    "TCJV62dPzqMzR@{7}>&h3~#q$VTFFD7Vo8kF<uPq+1T&4Y}geZqL93yto<opAI&u*!Ct_y8dmTKNjrxbt76m4mt8dT$xaTT9"
    "uSFE8z*__`dDnq%70nw#vkAuiW5<bvBIP1HIegy<T*yGP_<kez6duI`7~3ShF68g_|?ZR$dSO3Eg~_UY=h@;cv=s@g<66o>&"
    "CKfaoqN2Sp$_-qU05Fhm#m2GuZdcXg}xyV$rDJ$y0TplKu%r_VCH}^yVsFY%)mvRjJ@fBsYjT_-u@z=ED&#LHSU(rcb14PhZ"
    "NSxKKk5E7ngM~2eX>CB+tr*jcDJ^o9{@BhK-m)M4^02^~AH975Ie$l%Hnr&1n=%UHF_-LlhY$WsFU{6m8YS->i!_%wZD3m19"
    "hys>gklTPa6a;-0Gq1qe?{B9T=0tT;uHKvzFB*zsYMyz@Wt9oXo$$na;}2n5+VG2t1i8rR~WbNRTm^*A{?-BDETUiyOPY|Lp"
    "XYflE+8Y)8y@NDDKQNa4w~fZmA09iGF#kNV&<PA?0&;RyV~qSWOe{Vuu<qj_GWfvtlWW8VHWRxfv7Oauuq~-wZ}9-CfC%k_Y"
    "6;_oLvihH8Cv#m{{QzTk)ey^caH8W53iK5sq^=V<&o+?cQahP(D2CG5>M9^}a3&5~!T=FN^q3-;!02e)$eX6da&wsR|>qgoj"
    "SNl`SYv#5U&2gZvW$}8>fpl<3@<vR$IWRavsw#9J|($>Q7_MpVQhA<5Q%WS$-g#3DqJ&xvL<FPcTT2r4WoOS(7s;Pj7JC5Y;"
    "2Exe6;9)nA6e<TM(JHkc2PrJ^d-z@$kDq~Dq!3A7)JzQtjIQHPm<i&(4t2*iHBcP$;*Wq}KaEORxmdei@`V+Fw(8G?JQr-tz"
    "I4ly<Jh~i9e92W<lY*?Vk5kWt#asg7UUq8rb*+0XktbF3wHDnVGv|CNyFJ0Ij=C2V(z#?L>psjjU*`rv7xj}eA-EtJq{|-N~"
    "FV(B+URiM@)91k=cBy$mtspBQ?+@nNP+!0*Wp%Lxg%23zw}&R4XDni%bw0uO#s0S+Txh19nHO3{P$b7yvG!W;K>jLq;Dn%2v"
    "veBEu+R+|e*?kOlowAqi>JZm28|j`6bH*YoK;)vlUH{xUbz)D9PkVQ<S`byafld>*SzaxOER#utrVk@g`pX5oCo+%>UigKjk"
    "C^oj?5<0C+R%{W>EPkk^(l{!dYC&?`IBdXDR(q>U+hI(bC#3GD%RK1c|Xtugp+?MHGvYWD5@YqDpYy6hFD?thM(XtG`Q`KgV"
    "m()U~EouZC?<`eJpDBC3Gtz7+L!KE&dql{PZ0^m4;G>!Vn`|pgbw|52q3J|Gz}HF_W9=}r=pC2e*X}I}&ycHt*2G%o;!KvO-"
    "7MlJp{4f3KZu3Wtm7aDe}y%!`^r(%hV7Dp@Z$i+>CVEPkzM*TXZG`ULi56pdbWr3?+<oP7G&HZ`bPt+Hbn^3AFtunCC)wykw"
    "`$5Y?mF{d(^kLv-83ihT3%u>9h`tlvvRLNPP-DvXXyoIhB4Yl`dQja#Sx>@}OMFG6C<(ma(miR9Bj(z>rgl8~Cn%QVwLwSWK"
    "KI>xy}RTALiCE+kRfo&|N{a^^WXR{~#snH8lv5yVE0VG|s$nNB01L%1IzzU(Gd@{9;M!k9!W_d4rOr<K#m;N(&(d#IG^2kHB"
    "4xssS?vDp#JfD_7ZHTB;!xc`_^2F=I^6l)2JI9f_tX!+p5j~%@HIh`qMU*G#ruJ0>bd1V&|R`1|#%{&$E+gAssIiU=O(0)v9"
    "dRr5oSR^P2e^1Lriu%ZDcHE^)>HhpV4nds)Q|<RDez2H%@ecK`%W{%qKZO3({om^m_1zvZPntbqUU75ShYlaSh0ohiI~QL6W"
    "6tL}tc$COdBvihu)&6x>FV)8Pl;`2i@fLjd-7j&GSiM&ZX&yYIs3u6)pn^n)Sz;!>~bU-t9;^28?3VQw;bvjfwws%j2fUZt2"
    "r#DGJo}A?WuZnYYrZ8xq*Fsi0m9LA55$abBF?0pK$^EI|kTY3jORpcIH!BYSBYy^$pl_4s;6CuKKgi-y5P~avi>_{v-OK!e8"
    "D0yuS1!=1HLQc~$K4MDx(43I~Tzc0SKn8tm$A=9~xTwd>-29{VQ<RY3kv23c;m=1zX*iFc)Mbz7sz&E@wf&<bJtuYUoH%gs|"
    "HM(4`A4LpK6ZX|S@U-m7;&W=J~#p0ClNs9o_MpNZj3~AzXf~}v34`{VjsQZ4Zq$n@s&o2GW@vMTVbsf?F_EC{^ya%9JLdZtx"
    "Ek$~G)Zv2u>YM&Op6u99n4acz9s96#Jmik)a%Y)Ux3rRxBRmc%GjQKwCs$+>JJr(_i|mfCMwzd6`+xg5m(j1kHUgnR!Kfq=S"
    "6$I-h-_%O6u_q-kTJ<3*Mkz=h&<ur!QR6h-gJcuYA;-YQvXO*T-+eRHR*3)%ngQJl+=Kg6t6jhNl})hEpaR<$M}q!%u5ecpG"
    "=%DZBwErOw71N_a(xl=<m|jdO>TG@Fqy?30v;(EdHfO6*3%aXzK%&4dW;z4S8P*2jNx-s;d)HnAc}OGVnA>p;bSER0mx#E+w"
    "0M_>twbhQUCB04}Ji^X9^1y31SdKHx0glM~y;gF1AJP!Mb5UhQ>SLym6&#q|cxQHjt)c+56&omsNmLZ(?Y@6K3U;0j1)!GKg"
    "HlLxQ}F31n@UCx_@_g3^Xk3J3h_<BChzqxG~{bl6@{6ls8T+bNRfZf>U4L8>`!KtnY<MQ;kN8!{6ioP!DqZlS^-!Kl1e3t7r"
    "OkXlvOdD=AP=cS=oPy~sot0Mgc+bZ8jHJ1&k-HcMJ1Nqgo^HU_>U35fXi^eCKitFuGgTP3=XNeO-`mpeNxoNeN+dU9OFGX=k"
    "a=c!FT#|$hxMxNWL|lWT}mkbA<nPEq~uA$B(@wT2*?H{GcFs1+I>2>wkN=_TAOfFJdMwkj|*YVi#Y!3ogOg{L?FPY_%pvl^A"
    "-52`u4i!ov6*>oT3}h9foOl%vpOH=uYRBZEL|JYUN7WtTA{zSrUZ?(sd?*Q4P(ypm(uA+Kgpt%ABpm4Uj*j%AYBIP0xZh(O~"
    "9xG61tz+&wR<2&T_03goszsse+z*UaS+2<lmQFod>8a!oe?xKWKv$wJz@!F&~W-x5=3id^5%Q)8F7+`ywnloSKC5oS?WyGV5"
    "dxnA5@pw?9-1Tf8>+lCN0k(vy=hIcZ-t`=QEV1PRz*L@g|1~&L!6{<XdU1utJm<tVt6;CGFSX)WD7-?o1FhV5NK^H(}>ra8f"
    "T<e><h(f5r8!XF1QS$9jaABWtV*u%A`pK`t<&E`R%e{C;)z3^3rs13c5Ilhm&{OlzWmvK<d=QLEr88v&X_Rg!?M*j9(a{tA`"
    "9qExWItI&X^f|!F{u7`Y{hwgX<bcS8$&PSU377KUcwf(d=?5WAlM{Ch;dj1)%{)p_})<D7f^SxiJPFvF6z~-$}h%YkyN3CSx"
    "HLvnL=2-uj68li7$H#@8|NK&pO*S;WXLw2SV30U$tkbkY%3DyV6i$YYJXe<Rdc=A=n?|`)m#eVI^NfqLO*!B9VfaJn^$)g5R"
    "Tj^<Jf<UR8ggJVkwSKjm#<*wT@Uc10{V(E!s;9%yvmNTDdG1vV2pQ@q)_Yb0`SY;J}s5MIT&sts9Og#*3uqJSg#H1eFDg+DN"
    "@zk`p#vjRUM49ykBh_(AR*IF3)HW~3I5%^Rc%SUhL7cE1sM@H)W@DfyEZ$Hk&Y>*c3o<EissLgo+h*To%JuVJvls~0L8-$>&"
    ")0)4qJ#{!g8bJ6_HwxI8!uANp@Z4lj)8`mp+B_ZGIy0t|x_lT8auZKoGCN>!eUS%w%2mPmI2NAdcv@-_;bA5)?z5bYq0_}*G"
    "&wUI)>A$5YCWBp9*C{%4{0(da$MuNYAcCk?~`yUTaCYPtV#(hevX@Gd6uZXJp7J#A>Y9Ii7Z8%xlfldljBypU|Siks6WT{_X"
    "Lh>XeKZc^F>;=2ql|Gea=`J31dYc++#<ADgD$$MnYUR6Yj*LX$p=g&uPyU#^&81#IO?Co7Qnf_E@$Bz$V?8`DXmg)yUvBZ1q"
    "C-_);&=)Joah2ck5bw%4Avv%lHyQQ}37*o&YUU$aR;IjPSWj$kHhB>jXj?v0c9Cm_^w=R<Qw*hJdD4eY-jb&8N|0cE$!rhz7"
    "T4~G<~r`;ENqav;0;O~E0EHCVany)u@_#`a0upn;dU;{I?<qQodJB|F{QYm^$K_B3H0POz=3#C(S6nGiagTQH9)z+(3)xM_U"
    "+rijC_JfC&B=G}ZRGd?E^RZ>F5=o%MK7378uy#wb%!XZ{Dg?MUF0@@|m+0v%iE#B*vlux)ZKNIhS`+r%Ot++;n?o6^vKYT#I"
    "-qYd;aED+({F^fG07E9=`t-Lg_i(fmE&E7s1NXIvD=0YB`nUhni9myvR38bN<Mc7<D!}Bkd?{NDrF(()k&@4mPl(;a|{Z+<{"
    "WT$)YmN_nemZRaq6oj{W`$5`#IrQ+&a!X5tC<5JGZDF+|}4&<|7bARKoyMb||Ob_cf=B@jmIaLGj+v>Z$&GVHN50P5dEJPfK"
    "UVdPt|+pv}r@56Vc1Q@6OHs?uqwW?vHS?V~kqe(dQ*)y=Jm_Uor=ANwn(T1>qCY4q4r$)?1gUSZ<yRJ^vLd-o(VKGc-aZh}y"
    "vOPY9nrq*HLyvAu59n(g|xWIVs`Yeu-0k9>{!6}Vd1T^rH9!_&dgt+%4@4W`=PuFtp(Wo5L!~MhPqH1bC_Qnx=;)_x*E^bTb"
    "(^GeFM0aoBUJ0~OK@V|ZMP?F!(^Z;Cn7;WM!((^y`ejRR=jEIk15bL7A`*S;5-#^g1B1KRN-$AlB12EbF^vYG?BFV(RO-Nwe"
    "5i9x7~;^(($pPAT(x;1{ay997a98q!7{;}kEZ*ZV#8ZP$hIZ=vEJ&a{Gxl`QPR{*^YyZJWCnWN>AP^s(d|`=P35K2uVttws$"
    "?<Aq59WoE><v`D`;RcUrA@>O`3}<G$^04+KbCH7fTnJD{3S}IUixELiJ*EyRomf_)1oBUgSpRLEE3m8B=^Z7BIgZ-&{ie^bG"
    "UZiKP*X;0E>uEJtqylWy@xgg_**n+XxILASIb1mkV*4*9r%p#{sZz4R*UvQY&%zmIqQ+ZeBMXWa~(1VAU}G057x9Ey_-AW6m"
    "?(5X<8t_R=-AdQIGjRs2G$RSPNlBrHwSJ>CPJ|U>5sf^X)s~b7if|zXsfGcZZ_w^M%yPji8*vYXe-O2Y3aVK>9M-W9y<uaOk"
    "hAqGMxrf9T4DJMJ(5G{0cs^T|umay@`{PmRY7|1BNWV=a`(iPBGUQW%Wa#4w4>`)8A~erHJ38!1HQn3wx)xR2NQ<E%pM4)lO"
    "fj9|x--~D<*nl4w?ka({DAYAX14m&WB1KzXJ<2zM@vF$fbH=loU9k=^|(YT+r(m=2RmvU2BjN9UGFCkejGzA{Vt#Xj{fa(KM"
    "CI2N_va$?|(~s?k)KO2a(TX5^%{BnmM_|Sq2NMX~ui0OgMKg+Y4KBQOccg-`cEnrQSLxn~ej8AF)c}jpu+}0RA=YW%8G?$0q"
    "P(Fzp-4Hpj**0p?=<X{f&>IGOjqCMPN;HHAA~l2O?WzXUrSsgzpc(tRUr?u9$$N{{~Z?S(sKw4cAWg`AO?aNb#>NYsXZw-@<"
    "t&)*={{mSu2J?9CIw%U<fvAm7Wp)L0pYAo$z9#Cx1`w~=7*K!H1ydcMI)wTK@bS~CoBPF1Lt~ITczo5~AyK+rqdTKo~+$f#m"
    "^Ak8TJ(9+_37=U-+d_@ae8q~kx?eK`6Pnb5(j>4rdG}d+IoX_Y<aGljttV>wJV)lxFJwrUnaeO)7gUDJt|LwYl}xbput<8$D"
    "Jf6%jNC7&XzJELbC$6txnoPrH-cMtm$5+Z4k%)A%+EewNd_c+tL!WC3Hl`GBF8VaCm#mtOjlG=1Qc+4WpiYvIqB3KIoagk_@"
    "Z^sh8hD~&P`pdfWSV-mj%YtZ=3KTn}si^26o+68uJ7-vK5jSj=oWpv}z>AE*|&BL+t^O6F<UfEqxZ|gB5hdJ!;>^wNTY!U_o"
    ">dP#aj>09gC`l+!E6*lR*s@Aikh0jB^YZ{ie})SiC>(tGWOeJ+`!$4G6=5V-f4a_=ip>t56V)MyVV$5Wo|1}<pGT|JHaU4<|"
    "aRBdsM)CNTjU>27Jti4_zku9R*B{m8TY`LV*N8dE1ZkkXSy;iJ%_vC(1k5BNm+Cu&ssa6k+x2$`%v@y8rdh<EyZnvS|N9UMR"
    "&n$U{Pty)$6_V|k<}DGA_b<Syc5&DM>pVzXbyJ#hDz->?Ven&PI3O?<OErOoZvwa@L&E+}%=0zCB9`*y-u{a1z-s)>cDNpeS"
    "*vk{(YIlOWC=84aFJ^G;tKh<qg5ad3%R3<<hF&$Opc;_C11rA6co(&kurb2k~6B5wX3gS)Cm{m@-0HV_mr30a&NB{xsqTXX|"
    "D6@d{xDpq;cQd@?;MvuAr%+df}I~Rksz{P*hbX-B3_Qt<sn78$}q8j_Tu?=fUzyawCvWTO!0+H~VXzWq_>JCv}=PQdjJjnkt"
    "%sW1yyr=EG_uSLp#!8*NalyjsBM+<O`!wR0?4x4wUkjy`Fx%WE2wXye5fQp_25PAu-rsCfu!@Rc6^zRkDsAOIDJY;o0#6AP#"
    "@K)>=2cTLRWa(J>J!b|fI<K49RLt#h$Qm*jOMs5-{^B?~!Cr^gAD`~{zp%ZBfI|wG{wvK<rWja6IF4~wR82S^bde+ac<0Z4="
    "ZPR4Q#Z*iF%`cdap%cKw9p;)P_1fy^^qOG~>_M2Nh$h;(=1SOTb0_V@f*G9|q^Y8-dakx=gYXMit7Z$tuv+yF511lVz3W)z<"
    "cHsI|0<~p!mZ8GRKaGK8L0W7U&se_ls+h+2bswcO_4O$ENR!)@XqN>danWPy#RTos_;ei?e4!?fwX<=P_ZojaTOZ8@{|4K$z"
    "JQM;^rnN723}y6<xsJiuR7bL+|wEzi+MT-5ztUHo)2WuCtFmXA#Yw{Qf6--;<pesU8IMAd;2KkIG78bm?5OIs5K~trMHGjj_"
    "~zvL;>(cCS7zk*B(>^pKD$CJdBHpjC$J>cS_)@&m3CRj7k!;RhU{xL3Qgf+V6%Q0z#akf%zY4s$J+=7$$q)j`QEj#oh=60}u"
    "@8-m~~Rj3mAveWcyJ!5$lDn$t1*)D#boe7J1LVz5aEIyxN&WqbSjj`o~o*5e|00hyu-2gYBI#Q_<a<ni$|HYMZOf2;GXp&u}"
    ")2{1IcG;y0WJ|q8e!~BENp01$V2s8#YPKyQU0J3eZs$no+kZm&JK_1tt=@!xSrfyc5$3X>{2SsuhPxC8y>m9h6u*mMPI?fUa"
    "#jJ3NaMCwjUS`*q;3ITs@Kj7<3=^ZFt77IXnEC+<d?jd*UfGls2ZKp#E$ZfOUC>3c6By8ngex*)TmYJ^C0MtZIHIkuoHAA&u"
    "H7?28z3^y4p7T0*W%etoGYVg0JZfKkaO)2v~_@u1GV-YiF=!(36m?yNX^<zQfsu_;){@TKp@gnhm)aJx92o5c>6@$e+g(Qmj"
    "QED!aD3901)dS;>;%j_<3H8iwU&s`c~824ZHM_w_I1)%vL`1XtJ**OKdN1CSipxxGh_Tu+s@uOn2=)>~WuB17YUdC#D&H$ao"
    "R1msOY+Is3&{L_@eAp80fq)%+A>yUjtb8&CvSP$BZ)5x(N#JfSx>QxXVt!Mo_2iY-leNitm5N={+yUYIaLlp-uBHdd$DzL9Q"
    "ifJ~px?>%V3ewhH02j>@u9~{}la%1;Y8~^tpQ5cZ!cdT5kn2z&Ai44yXzEZ6m<jQvHFc;nNZc2PY3f+Gu_SFBkKUlIGaPiRL"
    "w@0`&RyCHP?a=x-}8h{UeNGf9adaTvt-_0|AHV{5Yz34x^7iI$M_DL-8IsM7`B+uA?Ro$kd%5{;XwMi1PiGW#~*Qs8PyI;-Z"
    "T&^B$ffYg*JgE0}0Uxg4C(7uBT&_lOLiZj*lO0*NBB=DMu?wN&-kzGXRQKn+(N|0{&IRc*rVeF#f)_Yi06@w-qCFr?0MOSh6"
    "BE^kJRT8=PAlr5tnouHF*Sac>2P^=(Fp3Wel|eN7M^@Ft9rE5Kl9k}I}ybB3q@0}2atz~2JV!oN34tHqqK>-j%IsClxAA~hB"
    "_JNig-D_EUd8R6@CJDFSI4ISqe4Pk0Gw_w0VIS#A++`8*zZk2SLTXh`g*3*tZ40V`W@s4wAk;B}|EMq^nOe|b(<uGM#MJu@C"
    "_RFrMT5-~M16(zNM@O7GqMV%r-)=|e(tyj3!71EEok^wmt{2EieBr1!vn2gI%%EW`s;vgO%tt%Eht%L@q6z|pJk(ZoQ)7FIs"
    "^Mx6iK@eDkP-Ebg>!UTDsNsJsF`G?fF;~*(DFOb*KcX3BE$_!@zzx7E{Ij4HUa{}W!UjQyScBq#N1T3Fi^sa;8~$a>j;(k_+"
    "pkh`NmH(+f%@9=N$Y+4UfPkD{Qovf-(eiFrA(c7sHRda^ZXqnFY_<sd{nblHLMpU5`f&v0a-P#5K<1NM$l~_x&OkX&hG@dv="
    "_4f(91oCmFl<Fe7PCj&=o%8!#0;6@EH_MvCZ(v#JXCc%lzQPh?K5<yoRv1Wu+(#s=fJUcO&oN;>*B-5?03;}R-p-f=rmsH(>"
    "g$a{NFClwz~mn#}=3)O7<4t&7hy~0I{m>~n;a#5_b_HsnZc<!^&SPrlnLD4gRiz-OpWf4_z>*4=$&}43c)#XzXpvzX>EoyVd"
    "3-AOSw6c<ge?qNcHg0L`;aYpSLN>=KvCYmae#bQzU(B%N$L$=#2wZ>JI#N*%{5OKT`+~4nAPgtls2<ZNR|I@UDAdftJ+2Z;P"
    "O=K~{S*T~)4Ay5zLwN6>zUg^GieK;FZfZh{CRQsWZ7ah>Bn-Wr2Q~gwKCJh04)viGHwLif;aTmB=ZJ!P(hd`V2nqmV?;2(GU"
    "RB(HPm(zkKvTq8Ua2>HlVt+_evxG`qH#Cr13-qG!i5We;v*?WJM#=nzDoS6u=?mGO*CGU&#EW;)Frvo)RkV4%-!$a?4ah3`y"
    "GnP+NmXjPDHc6CvdvC4<8=U~b>dWWX(BHZ#23SgTKE5UVg@-ULYh52y-$9<8TQ=1N)zN><k#*S8Bisn=hMVVDv<(;wzmx3E2"
    "Auz-NK-K}QN1gyw*D+En~fX^!m)CgX5Yqy1R9Z<34bxmXSQd1T9#mO;+sKS1_GI>6du6(T6%D|E)D*>7*DTqn`Ch)y(Ak1}P"
    "jS&$#g1Hbw`0UF0LTYrm63vWjG#W5KBWKvSqmmxtEhqS+T1AR7p&EE6uhXB2RVNR%6>PUXBRRC3Q><&^s8!?;dlp0tTL-BkI"
    "0d>RMw*sea(jXA$>&N%Z#;(jsab_vbztH#9WsJZ<_@<(Zp;UsxxR%lZWNa|L6N14n~Hd5p~CGGl%X$?HmB3M9iYzb4>+hYiS"
    "cCVfm{p(iNr5ea4nwkj5tA{XEWHlKQJ?^w+jeHKSKCqVKAjJWICdC=?d-y1gdL|tm>qx12SW3gyizOQjChS^V-Kd@&Ds1nhR"
    "P=*+(K!ySOME$|=p3Tmzlr`tCrOWtP&)`F6PczVb*)VwIF_s2X&Bu7V*jUeE@On=b{;2IdtAeu9$XEdcDxw$93B3Qkka(lox"
    "@4aMeN6)1R-k~q?ZPR>a(c9~Eqwrm>XP5?;9862fU&g*MgkWOf@*3qavkM+k&p9=KTKd3}oKScI?h@dILWS0ZQ2|;m7P#hIh"
    "*9FCyL2++T9Uc@H2*oKvb(2sWClpr-)wx1(w@@4~$oeOu_sg15V2M5%R=CDLuB5j96(?@R6YS$BQGLxd3A;Ajh6`>GzDI$d4"
    "YA^DwTugF_#}r-^e@I=z<TJIfDh4i(c6;3ori;W<2^?7k33!_bKp44ALNC8{S%xAS3pDgLktvrSN<-(DF_ECD>2i`-?g?=%W"
    "=Mc?~WmK)UbqtIDN@i>D#Zqnrg|s{8=SN+AlS9uRs{g{C4yV;4uKmmVog4IA7j;V^o0>G3FIQ7e5N18)8MIOTsu>hxnO4kC("
    "8A#n{PaR>25%wuDgX=Y6N~_&e?&MwznDjHgLej-z3uop%uP3lI3f-m5G6k3H=dmSc)pTAH8Q&OcS^2eP-<WTz1C5i+%3<X2r"
    "eC)$*r<_hTkSoO)L8K>rW)$X_A$(NM(hLY_nxh8YB&+30J&m6l9S~VP!a?(Nb0emm2yYhBkLDb=Qp@kDI*fPdHXuK7>Q!ZjT"
    "L!Y~&lY%+uj@?~~v6>$_NKI}*`d7X}H*l&bnn`xE9{g##i*YXOJ;S|9e_2GCxjJ9o%qxui8f2~!@<{RL)K@tKb}ab=PW2<t<"
    "d~v9S<O!M+sF{L2>i&#PRH;ZLecE>DvM>0zNM$GHlE6289faW(SnyayGnoCUimF$(I=@-rtfVYAl{4gqt51;?|!zLWf&mbzT"
    "pF9c@fFv>!^al=v8ckoMOc{D^`!eMSZzP$IH|exS$ft^VW!guNJW}sm27y>#VgRF&A>NVzJ)}$Xa{Gjx1qXC~Cd=q8L;!3ot"
    "HxJvijOV#egQ-5gtFzQ2|3nIlQVU!jBMMF-7&`c=;L8%_{jtYou1Qhbpi!M@wXdWs9G>(sEI>qW7z>VYHG{#iw#-582!7I-@"
    "QJQ?s`nj>U1{$_Jz4S%8HA|gQ?X*Q`WBdB$#gzJ~f)buVm<;6f_y+atUqN?j!?;VRR%Dc0^4TBKC2-0EnM*)2uBDSvo6V7|D"
    "zh_E2-a$D}?BFv?WGh_HBz14W#;oUFgLxdyyq?pVEN)K_&;Mi2`LtNpS9tl1AwAE`r;yDUb%{-Vjq4N4-uy2pQM$yXzNT?c;"
    "7?uuhx~0XY!ih4)mbS-!jnQI(4eFTOdV?^TPcgF<4Q`YT;-4y-_y=LgG*Hcsqoj8zN29)H?5}{`5afYDZYH2Ji3<Nj><1i*-"
    "vdfV*vpv=3@K5WG>d>#>n;Rxz~X^6{PDyXD^kI?k^X9!$<mk-}~6qL^?N_3DpQx&*yisD!FIb^FCB``s^H{<ra64+Eapvx=E"
    "$PsITEkebz%>SUMM7$XpEgqvzP~o|A8q$#<Pn&k*FrYM)<s-<)&q72T^Rv-7S`a1o!D(8dq`TwNN}w1CIPUC)Rf*fdg%AfVw"
    "KQQev)u{q3jw4rJXs&Yl$7Ow95%d7dff67A|`3pGWcuq<IZN<CdA4KZjB8%?_z6}E3QRTBM*_PDf6PQVAL=jGI?f(|WvG9nF"
    "Hnv%vA*1TUe3skuoox~_SolUai>jys#WpyNqAKjJQuGJ>_DePup5aeEhjF}*^4^JLQL&X<b<wq4OWKKvbPZ0BcW%b<{@wU+_"
    "9&GP{|^L>4>X~(XllEE4BxW)kK*Nfi$q-Ho%)CL>%EcJ5SDCX#;pRd;KM|}F~_e)EH49AcRDYRlxTGasa)5|9`Wnt_Oc?AtY"
    "t$f(ISL8Y>h1}xU+Y1C2B?utK}N}a&9~|TvC|aw0LTM%URHdsbg7Qz^v`P$X@Y+2#EwVr_Kr<Vx58mbq%IIpgmqRfoY#1J!D"
    "b-=ul&&@5x(?sLF)>Q3dA2BX7FXOj!Db)WOP&%n=wlkyP<lic?hu>~Hzmql#D5B9ICLTAizB1fWBOc=$&5MNvh?Nt;X1EKn*"
    "96+*kRLyHAb{|`QID9%Zv^SKAhdSTD;X8l3Wo0EAx#rv5gB~x*yU(!wY*1f=I0U22Xc^0FgBa|-8qu?*s6yeIWjnel8+*c=*"
    "d2v*>G0@pGp1kL0O8)h++^q2e6{Wigi<!$q$hWiej93>RL5gJ+<5`|?9o7srPWxW1XH`#C0-Qpgb(l7}1oEn{;0IRVB7bK09"
    "ZD^Mwz6cOPoqFR^m&vp=uBpzAWpzqq~;_D%6I`1Es$T7C*8=*_W(et;#atqqC8gJP>q$-M&$dEzPxEnpU&0%WaeK#{yjCzO;"
    "-}@fa=HAhx&|J6yqZp)Uw==?!FwH7t-gfXD}BjW6l<a_iU^{AE%OW>MCSxZodlN!h8xkk#R^bgV3rNIu4Lf>yWNjF+;q&0Z#"
    "wp6k$563wEcAM%k_)GD{)9dn}7Kw;RPm>OY<erLVO${X&YZD3$&(Spc^fZDIsou?D;+%_sk!A}=?^dGx0KUp6|5+YX2h1(%~"
    "x3-tx}AfuH>#&AZWi(=xNjP!9VTpcPy_TgAV4{Ig0k8qzo2V@(~^<vej9LySts^MsmP!n(iO9Hl5lJ>3X_<$^S)K|UJ(*}}m"
    "N>Cn@_OpNMd^Kgz_X*|)YWf>eGE`J_R&k07<2Vt#z~Edyok8>9#0Wln7dZL|;AdIf$@DoX!9;}&)!b(U^Y(fE0~q8?{sFy2X"
    "5ab8QAma`#F3NcSZ)ECu!aSc8}~(AJ{WT`-K^{qu=>9YmJPY8n*FMpNtjt>iyw1lQO{zO#IXP!Fsli=T&fa6W#+g&njkMlL3"
    "y}T-k@N&C}g!zNv1^Y;GDH__P)opO#2N-H38WHJM~47YErn8X`%fxgU|`YC76=5p;dW<{|SF*YDXNr6R*!yX0qQqib<I6(`4"
    "p6Q2QqwLk!F(>DL>Yvoo3q&ELq1R@9I%@+a#lfV<kaC3@44ER92TTqQ>YHTV!j{n0<-eUEEdIK^K`->2l!@SQBV9FgB-htJ}"
    "TeqS4Uz{wH#SzP}4v24qm1(v>sEOveR{HHxz9Asey&i3{#HJHawT?n#tb0$!?+?<^AbEiMm*a6|Ysgt@dnXzu@s-unPD*8>e"
    "f7Y>|hobW$Ys*s!MOXF_q3C|&;WF&45o9lF`~k%Z8+mYOfWrGz+gK&Y(L<Mp8)1IYT83?$%bbAUWbAQ&=Iz~<fwHQb80INW{"
    "-Zr6=Tf5eb{^=42sPK`anj+9`WB-)z`*?4-`{&w;U+Fv>TGKIT3;p1R}}@<S_92e+B_{whkjCAdjY<aHj5Sy+l5x{NggogzV"
    "PYWK$wj?EJW%qtVwE0IGuXvooum4C*>Q^_QMJ@L%6MYW$%so1eL)YC{2izelIsRQu}UM<wt6<_Rdt>?d32O<+Ii`I8y&2=ms"
    "X^s^o?S(bQ}+S=?K*5MR5>u?kHI4`<uUyR_l`D>yNTKUcpMkel<Tz$;#d$e#04o~?1D-u0`5)%6=6mT8Mz5@go~P0^Kam_*`"
    "q@#M-sZ{)o`BZ|6OluV`8qA#zMdfp1W?-mxlC}TK6=jW5{{UQBQH;5a%V<Ym7=bK;#VN}m8Kr4R`n73=CpR+b-n;zQXTK3*h"
    "vU_gKjDFcYa%hR%iGllm7W~^GG%Q_DrYPID8)Q{NGr}P=J7v0EE)$UpuD52_r=BANR3h)K00!84Dw}>t$Ll#im8QXe4QIJY3"
    "uchtlDPbf;}yW&j|t5@y65v?=}2z|G}E#f3Z;DzB+tfo@nz}!og2OLuLLsQ+#PkrZBWNTI9~`q-v)bmchluS{SCnF9V-SApq"
    "KgbY|4)<WC^AF7BeQLM679MMejzd<E)pd#xi(uv^np>J6>;5aRmbI)}~)zWGfCi{qG45GHY~O=)81e^KudeYpgg3!qC86=uB"
    "PY5@v$x#YBsm44W6kc0IatY-E3UCBKFLfd3r5l*>kL<w1u1m^=hQkXz~PtC$x^qle6jGCGN(@QkU9>)d{Wv&w!98$n6sC<X`"
    "|&GZGllHbC9z<)kE$)7%&lDpOHMG%a(BJD*FIuCkM`DO4TW5-`mlYNHHQRfE#{8s)7FJzpUV%Y=h%jJ!SmILHx&xD^J{PTqT"
    "WuAi<)0_7jl%GG*QJd2+Bex@hRCHFp;dh)hR=2VV=nr~k9ln$Jl9m##;o(k5pGE|_1$X^WmD50R>ykSr(5=lC8QZJ5j-4G(O"
    "Hb3I-Vk@CH^7C+3f8?v$HA3_(LDi962ZkVw8JuhTlo=!_<9ur=l@~>Otnok+;k?$)SWFb>6Sy10bTr?6tM)-<vi-29KqIYeN"
    "KJB9!f^q^~1QLTTI*ZZE9QhA;s@fx(-3S*A$choknT8BM{l;R4#+CFC+T_<*7<QLdeJmtVrf=n0mu98q1&ltPO=QuPy|>``e"
    "T@?t?8<vE(}YzA2oFR1LH(LOv^PT#wc@@|;kqZK*a+)vo<H#bpYZx1pv*<vt2GrH0W6CdZ@Nc$WQ&y38F13a)>ctPJUGB_&T"
    "yn?Te0Toy6kgD*`HNaWLEPU^QqPuv8ieF+^LD2~TU#_I^R*hteNW8Zxl`L}1mav5lw6zDsw7y#e{X}XRBR)rBi#W{OJ`Hylq"
    "&?yhcJ})kp9GatO0nj8x1%TQ?JjA_27|M!J;=Kty{QUZ7JRrok^!pbx%y(D7lxS=>YJfNtVArxKN^$>mQ5<n3fEUX>sNm0w2"
    "S*@Y9JwFyV)=VzL~)u}#zg|5xl#pdu9Q%laMDEEA}QgcRE$&Cpj1p=^{^;>3hlW3;iZG$FsZ1^&()|3FR%!etoSw=wAoDW+l"
    "Ks?JHRh!lnKHT_)j>UUUYLB2sKUZ`l$83jO?SdpI^!w?jN`u%ta-0K;do74F&c_kxh4{v^iav_C3h@SMu+6^llNISP~}0aEh"
    "S)5a1AX>9_9#JugH7@dJ%}FN#6$2DSj*fs}4u%_5_L)_cysXG!=99^OpTBA%TZurH!W=E*V&!LJZb7{C^kllo$uXjV{y5*u#"
    "TA_ZEXq$K(qw^Kns-&GdaKo#44d6+15PUT4D=Gs20w)sI}%wlM2XvU5Do*mO}7$BeHi&S^m1b`ne&?4C`-OpWn+M|6c4QuPS"
    "$%c#O11DM`@@Q?(R(FoM!&VIDxUQi0zmd*R!{30ylGPGHu$%R0Ess`rvVnTH+!J4P_ZzS$w9vMw`qos_EecMqo^`y2-v~1->"
    "F=x%4Qp*N*)#7wV3VJa?fbO&G6cljX)Q;&074d<n2uKS9rBR6wzfK&pZ8;XJWF&#7udAB(I_1oZ|Pv@#(IT*lntA*apa|f<j"
    "oYl)RONC9%NT=Lm>}fp@$|Mbh@*IJlLmPZ6*EA0|mx`2SL!ilg_s!*wNUQh8DySu7Pc85RH)T&#)h<qOq~p_li2K<?=M^A;v"
    "~j|L88h{th)Dc}=*86F#k{?8w$Rs)E34;w2pSaV?4UnsXOlo}@+-*0oxZR{V2gNptu7)=~BiZo^yVL0abKY|nqh@#J@EkG7h"
    "gXn1V6pL(t2=KP{<y;ZM5?^h37Grp3-|CM>?I*y&I>UvTCOy%t%Z(ShWL9clY*<YNoiUr&&xhbz`dmr)4hQ~+vJ*s7dNz`{$"
    "xVIWBqw^y^Bs_e?@oL^L7M#?f+ZE_sY$Tj07)A4lq)s@lJ+9cO=gMf)Ugo|qTIA{(y~h4cC+~95Ko~<0kVWp&p1wH%vF3H&a"
    "JMky@<$@VW68tGGwS*H)SDT{mVSx5ySb1Mc#PH@IH!b7^SD?RY*o#WZen!7o|lQ((2p#X6@+&kYwqve{06D;C)4`uw?y>VMA"
    "w`<awBUel8_>raHJEdXh5!>Tf^@dPAYyNtoN$R^ch~wZs5jSK{D%VtAlitVhZ*S$~s2F?V=OE*rgaN6Tg%5qe2`icQ#>iEl-"
    "d7bM}f`b$xdvnA4BG#$ein@iqh!u1^)m(Zw7om}Wy}mk^++O(Fp|ydt}NnCikb>JVwU;^TCA5c19wPEbuCgULD(J9-W5fo*s"
    "IMPK2{LCyAWu!m1!n*OUSWQS*Bz8{T3Jwj}p6CmK5fwBHR$eV)%a;`CwKLa;LuC)&`d29v^yikkfuwo~*8N{95R_o`2&g=w^"
    "n10FwbfM#l*QmcCWVxMs@;=?M_{k<p-05#Z#uZ0+@Vy-ugfD^}p(AN&d(l!Latm(eW#8C55GG#R^aIV@gS(ywU|-pcBXmIgV"
    "m86FZ^Ml#<Rq?09b|(|N(5}M%2|P9rQ6v44#%-D^2*dhRNc|e2FS){$@`kRhYU|=y84py!;A9H428AZi9B(%P|UE8$cx^@!z"
    "IA?`L<k#zjKp1<#lGL<7enNmF30Rcp7{~oIOW}RGjsqnYF~(1Rk@uF$cNURnNxJ_{8+gr_~0$#Z9nI1u>hMa*_<6p)_r^w=x"
    "qT8ix9evd+tgyCH|N8ouPw_oxJ3l#9IOvf2jh4FSFMxsI&^C5QM$mecZ*x79a@vKl1q(f2sEPFwbu^NSMlYj|B!#Rbp4oSlD"
    "X&nUVVwn{nD-rJ|?E~;1+vr~WQDiu2T?CJ?;^8D0JQ043_v*X8^jKVXbJxuavq_eUaVXo>KYMpwjlaE)ex9>5{PszF0^2~`p"
    "zXkN0jDumHQ2+RgXk~dkn49?2p)A$aZ#>0HNXh^BQPQb>BMDv8?GP$m<s$#dfAmK@>{;@Lz1T)KSATA{V(IK#i=;1qLSeE%L"
    "J~4EZW*|=k`W&FpmNy@_sGEeE>6flOpVrrUpLg%Q17!$rQch8P5nDBDc|&BWD{i)zkjxrn9*&%-{h`L?}w3Y>RdmJ4|=K-{}"
    "X)5PhACb@Z}Qfl6W8AE~|Fo6dYSc9jgi82~Ff4{SCoZ`%97W<mL5e6syKbMU`;GLC_(WL7aK<t|7&}tYD_n;tYzHf@3W+BF#"
    "9Ak1!SXy<4ne{tl)+*fjbguc&1OZoX!uQB<IBfDCSZ87UQ&%ok9-8+x?@Eyulg_d!xcse%XKSf*B>h14Zns&J(&7F77FVXTK"
    "TkQ`xo3<t!zu7f$>(VY9Ae1J_1;m#=C2d9eTL!{F=lkhJ_>6CoHQu);VJcPAXPEnb}!iLf*YGJw;ES(Zo=I~PKl#sj}`PAhY"
    "%=$VCEe(!^tIv}!m?6>AlJjmB<XxZ3^rp>{e{SXJ-61Ry1~oMGD5a-vmq6FQM0m>e2FGD#BljablC;O?X3J-JS(-a9gV3)$W"
    "fquyj_@};@S|@(*wVwZ{i*v5HBy4Ktl;`=YAzy+P9LqA;}|FG7F)Sn%iE^rVlH+8&rVh>53jVVb!%}O28oi<hd<W)O*7wLO7"
    "z`F>PNpnq93o?_oKQ?<>e4*SnhE$)XGx`e_k$A^kX~-9&OWDKi*@Ywvf43b8+|-$*b&>s4kK**5?wIwqfMA@GkJngkdx^(sE"
    "ij@5*qU(j)rHJGnz9>z^Q=I-B=acE0A?4f%IPy^y+<9ehgdWuNK7jLd$w)!IZlt5|eiFTLSY(0|gFfnhKp9lqj4GEb5PFN09"
    "EwJ}8*N5%uMP&wyRBabqZEN3b7l&W8rKzR<PN|ugiscrH{6{PWIwrTIwmR!*Ed1>h-9Ig5U*ScOvM8C1j7S#`&Psc@5)?f@c"
    "OpU`kp7sbHkQPCRzxxZ{N8}eqP|XWrZS~=zbvIQ`tIo~(uux&yMrg`ZKduH6`!mYN72j+kSQx$(Bi@)td!=B<CGdxNjJg*y1"
    "mquawwkNud<&TL%yb$x?lDs-LxjCcq0xp51!F=CB}Zm3NzQlvtwKxUb~-ou%d%k|5qY{S3ygG-1JGO&K;icy$Ns!PjbX;bOp"
    "1@=iQ(o^EMDb!w#q8o0E#znHt(dL3BPYl5Sd&0;$^6x0>d>XWqBS}UFhfIkMF5D;j7prCv}7l6?5@@0BI9*o(e?XX%yy<(2g"
    "t@1~ngtKA|xfj5*BNCo%w(#~_G56Gt&7HNckdk_nRNr(=`AxpFeq{cnMY5aAWpflK94`sqXPa8&UI`SdrCFH1okWZi+r&PP6"
    "`y{In_6cv{1x{q+nhYLK`@wkZZ;a&;kD<<L|F`Q|si^IR8Mu@W_CJMU8{EQ-1;d{9?n8B%7U_dew1~<V&QKh>-jgLU~q539J"
    "d!yG_c!Rg`4`i|4W(o}5VLa6JyhuJ!COv2K2TBL_#TlwDsCl8P@AC_97Fpavz{tj+rj{5c*pJvjDFzkMYDU024JW~1ox~zl#"
    "Iqdegp<=>rn88&l%gQVu^9D30ewhy{7+wlPbr-lPpG}ic@{hDHOQqiP5AL1z#VJe5SYty*|BHZC`}zBrD;Zu<ycowc5;?=9-"
    "`qA^mz(}6PgJ~4wFaw-s^TzeNo=PBBwCjsiJwWo);^;zum8zMeG=~LRG@|#XkuJTcxZ70b(<rD`rO1=&EFd`LvF%TF0hFP=f"
    "FUim}y?;vs2rHE*^u{)|8L4MSw>UIe8a%r?jDbj)VQ?02ZMB~Y>JF&iJZ_c7Zavjd`G=`M<W5FK9%5dowR+a(a-qyMZw{0*-"
    "-08tv{Qd<Q_d?aVzDHisnkm$R${0<hh;G6m>LR?*zr^8NX{CN{w#c$m$gZ_f!Rc`e5Cz74ZWA4LBER>=A7ka96uAeD%(k)U%"
    "iil2U-OyiiyhfS<T!<U;B(3q8dc81V5v=N|+snB%x~AC4p0^56Mr)8}%71;|%*;G@9<*>Hbv;pOn!u|QDd}Pp+qhRd0;a&4`"
    "!doGzXdKo!^nFMaJY`o92N(d>A0Vu`0o9pb8Tob>iys<M+@si5qOyL#XF%$jYyGM%Fj+?11T<4Ymd`=cR(>|N??^EMfD)M+p"
    "M_{P4u~Bj_F@hIsrA<mz{O?O)rF+7W`1r=Oq)N;HR@di@V}&<Zl!BnJP+}7qt$B(ffY*6n?w4g3s6t*oqtel#_i3HuDj3C-9"
    "HMDjICfV~Txlnxcl%;<MI`WlF7#g5p&Gy}LX}gRInao8OrRd+N91XS{YB+<OHW0DTO7f^B1&kk6CEb7Lp20aY&9*YtDLPH1v"
    "4H~*LRbmQ4pHe|WEEp!55t6lD$A|FhjyVd4fMa=5D{<a-TC)@|Y@0DmB>4XgxJ-esE&e?EZPVRY7=Z+-AWhw0hcj$z`jVV;k"
    "usY!>-+kn7^kxp0UL%0TY%fS#BiBFaU;2BXDWiDTyRoiUKO4F;bXl^}orb$=$Nk{6J9jGGNxPnQXXx^1(Va2FzfMsGZ{KZT?"
    ";tIkTQW4Lr@5b3g>UizpK2U&HY@i4#n+4`jXNUd#Rx2IpJ~5d92T2<jN13o?#v3Pb(h-Z(jeB%$5t4IwC}0vx3u`#I4a}+O0"
    "g$J@g1fv3}eW64WW&5B|TR+1B|FoXZF*Q5z*+hC;Wc|)5e02Zy#)<8x4rQRZ^)nr)v6e2SPPebW7Ur{FAX9ZEA_!ty9pZZ+z"
    "Z0RYFf4%()I6;8-3x{&$fkDwC!0+99WddF_Osz4;Aub9vMroV?4rk{8#bkEk)4-fK9SSwTFvTzZ%bO?MtmJz>XzA1v>EqiCG"
    ">@A_{J9a6#?xVY10K(;FwwAb$C?k-XPOu^OGYzn>S*D8PicjZIF5?}{PgXy~)<cdL5V4;&~l|=_mLtRAIt^~YidlqW{H=VOt"
    "1_D8+Wz;WpJYNT}NNMXdbG!Bfb#8yE&h1J6!Q3Wnlzy>F^BVn>U2v{9qj?oed;qNenJgH{Q(4}e$bW=8bHe`?9<0_8!tYJVz"
    "c-<I+bRar-vZ$;JO_N%1eyBKohL!;Xvx!p#Ey1C-O)aAx}!<^+!=L8i<%KccQm+nTD*xr_wiGAjuaqf;$KJ_*F4#7$96_&!z"
    "7+W(T$7`of2<E7lTqNE#c$f@`+FofT^_2_SEr_g`OfB2DmZmpB9ftp&K3+T^dDRckEOpk6r~sk<JY4^(u1fp^R}%e)pUiVY@"
    "M&N7R~UTZFt*L3}uQnY8%RlI~q|$==^#XMEwESw`xUC_%;Ruy<<y%;C;-&aR0+wb`G_cqIB@19Hj!+V318%6;Q<zH<i`LUqY"
    "}O24X@hVo^<-SR}mT6DJVhhi|uI)-?PYPuQuRN%rWTC5+IAN|r6*r?wHH&-G&(ieI&f$}(2bl;|M&CLLJoe0uq5G5f21*Fg4"
    "VN&CUJU?9|i=@*6kL!Fyc-P$6-d_<N6NQ7BPcDm`Hifi@ZlFXI@i;&|#e$1_({L1h(b57h*i7L1$-1C7Ao9`vs7xaY1<IvQ+"
    "JgLJU&39{Sc)NEnd|=Y7v6=d&@q}jt~2hnt1a4{9LjVBE@|8E>WS>QnQP^~21JveNd$;|mRiStVwnY}f(x=B91vf!#t4ek8~"
    "}3V7gRm5*4(V;K^>D)V{e8C?pfrV+4vKWBRXUo+MW-Lf7KiQC?M{dJ7}Q}Qzyou;1j3xwvVQ_BUo<_p$Y})?T4^Tf=$rdO!K"
    "pa^mY`(n?FN(`!oj|MBdmwRKZ$j3e{){lbXOQM#<dRocmn8y|CmV9&_$(oWF`=^{0`>wGoTQTZqNpprL7GT8g0Hf0uim?aW}"
    "B<jFRsJ!)ZQy&QD^BoUfE?W_AK1<3fPeY+|71E$*}{LxF-3pq3_z_cMi0U9bnntP~t%${oTIjpEAUKdID^iN&7#-;u^d`oyb"
    "=qntFQv|P<R3wG;FzFTT)fWd_zE)BYzIv+&8aabY>A*ITre39y%m3v6XKH&aHaAQ}eb<!^yRD4xRP3q3RzuXH614IStbnKns"
    "8MT6q<^d2+&)!A3$C2MEJ$I|syca?^opsNV_|fqPKqpov3Y0PDDG2K{D*A0?lS8~21-BlL`K@)H>$c;okKYJ#)sRumm0Y7e*"
    "WcY<bfW#KR^x!*C&cWg7{9x_I9pJ?f)>Zr9l*GW+ZE-MJCzgTV{Rs==%+CzeYZ`a!Il)`;aY!`5{%NP$J=nG@a{#Jizo-7HR"
    "&k4yhK%u2iHGT$9j;tM`DX(Qdv$d7x9rQ4yI(PX9caBa!|fw_8!o;Mw(P_kM<IvAy6y^Iwk;T?(p_eLtbKJa}{J40IEmzeOx"
    "*$}UdM)ep8ZP0)8I&|<#RM}CHW*`W9Ub>xUOI<t!D%^|Cz@ZI?(A^Ohq#ns=K1yMjcvrCYV=jSPYWSHLtTL7a0#jWyi8FaW$"
    "XmPd7R2S50dm>K#i7ozO0lZ>`r^ui@!*#qK`lac~pfmsMrYj^m?fe>H1Dl(gQY))#WjxU>d;wENb{>j5&x@c_n*1hZc4Je^n"
    "MoPTDG%X#ebF=c^$u(=m>uQ$CVt95HTU&RZBYk2tOF>(T&_US;P>foswrj_+R0V-Wu$Fl5q$RHRes%Oa=m;sUz80JF+SyncH"
    "ka{7`!YBZ_!2KDzz~Vs#l2j;~2tJkd-=|h0WfFw*}Wu#x}AZJwJ>zWuE=smj5ic#vn{z=)$Im=HH`SU}kXA=M8jn8|7eIf^T"
    "#z<#|93Iz$ou;S`;5oBn^8*36|>8?ZpkVKfkUd(h|B)I9ZPTLX%}1@6j_Yy&mRW{P{5jCasZKd1c9YBs^ntWUC42J<NV>L7h"
    "WE%MYo$^t-DfhnH3yk%C+-Ms=AW?2&_xCJiAv?jdeHgkE4tQxzY=eIo43xzHKBXvxq21~`(=%l!wPxU#P;;;S;d`MbTN(DY7"
    "+dwSd4t*AvU!AauBe@UBOO%otkr9~PT|K3&7#jBx@gO~W5d9C_N9uEDC|FikRzigN9z;@xD6<F2?&f294IKLkNBqrch*~}s%"
    "!#BcKLxY(okhY!M668@WOzT;d~dE1Fh&~!zrtUm5*ET&)yB5+J%LL3VBCKQM9Or<cvMfAlD?#-qy;x6bjntq{Ay$1YJff)X2"
    "n?^d~9Uy9_r)gt9~-Q|C7R05yhgR=JAa;rxe_Nhj2Xyp7m>z$&Gbr3ugXFhTE8ds25>#OC}E%P$SALTtLBk({NE2hD8%dxJH"
    "`CS6&~VAGLsV?V@LW8>VBvBkW<QNJHZ^N*o|O$PbjrxzxSMUx;R6Gb;aG6VDpg2*;><@nlZc%{l(et3rJ|s8yKNGbl2j7Tiw"
    "ej(~!0i|vKxP#A(gLbNbW&ivV2#Id$3G|@bMz4*a;n(-283I(Q^PkjmL8W33fjz~T5I<_(8=SYCv9qsB@>o#0!v+H60t?8c3"
    "-$819qdl2fKN6DCy69dT?`P&hTq4Gb24j37Gi!e>2%U8<a6FFp351j--XI~|V}<5~Cpj1RCcaE&%&6O@2Wvu^^MdmDiqdWbh"
    "9?&Dy*Y~?1QAhEDXUc0!lRfiz*!W#<eAPR%8$X!`lP$f$E~@h_2o7um>zyxo=7KngZEbu!XOV1AhXS)BLrzZsUf5>2<%;#Ly"
    "+rjJi~J`j&!Fk_~kIJXH3TLc}&FV9;oh)L{rl42F$HMeSFEU?iGcPgzP<dQow0E9yKA99ZkR~`VLT-i1Ab256Go3j2og_`?G"
    "S+V_b&wb=S!@(b2nAteI?RHTGm>?Q6z;1fHYlbYM|F1;si2&+bq!w32?{@hd<03<8{;uy#OxmU+x4KuayjQ+j<%&44alzRtw"
    "A$a5PkPr+Ab)L@h8URVCK1}jqVmFe6+*QM*aEPPYgq+Or?ZmK=LpS}gc0=Ye!<T^Qi_1?Cc4_LIevoM7Zy^E8-6tMk<AK$?b"
    "J`?d{UrJ>UX)reeKUhR+hsNOK<qWF7`0FkPr?7n81H_!cJ<#AY`SD+RpfVfl_@Bieb5O%NhJiM>qd2KTiqbwRG6C`9BFn}q{"
    "<fD;&_Gq5S`lkX-pvG>!P$%Id4>$V2XbDEd}am>i5rd3k$I?nc;-gj_~mHiS^Tsy^=qH6aO3JWkMcOM64}DL<Hqgs4W8E8uI"
    "cN%SK;Tw2qSZ1HtH0Sy~z?anXIvPc|ag_{40lNzhBi@X5wikjnrBHz?`<HGl#%aQ-ljs%RvZLX3+J?!`MtwE2D5~EVJQWz$;"
    "j6^`|jzSDz-{UWya+gs0em+%q`z+ix($VMMw_Jmx6g%J3MM0JN^3ro0F6jzza2B>Ppo3Dq|PnSm0D1%?btPn#hl9t(AF&WF_"
    "nhk-~>@0$tO9A0;f-DkSLzBGlL>xZk~Q+;imIR{?UvA{Yrv{b)^$Tb0f!{?L|)uO)wR8s56ed~qKPoZ^sNXb6HV%A)D&zv7M"
    "odU-7dlcS~yx)>>ah4zZAY+|fIHojjsY@hu0xc3|waCbe6CiGjeXUCrzt^QUc|sW$3?=i*hkgv}t#7VSqpMg!j`Adm&I;U#?"
    "pN<gquH1Ll*eyU(AN4NBv$&X=%Rv$C&&!#kZ=3AqHoiceUWQC)h+Q+5JZL!4LCp?5M#536v^Ox&5LAoif5GZ+D)~hba>*Aj-"
    "fzl{Q+rwHqq6)3q47Z9Zz<zQUqLcQ_jip7e48K09bBHK_ZliXAk|Y|3~7bNZ-STyQ4$tX9hB$v3{<$2S!*S&lnWn#@12nr*p"
    "7*ARDTDT=1+ivPX=(7-Po!Jos34FTf{!_#4}1;|oFj<%Dm#S(@U70~P8ihW_{eWiyjZ1Vd{f2SP3EXDev{PjZswi$V(dNdoz"
    "}`Q(3k@@Z0H$*h<a>}1X~d>M~f#!vinaI(8NA=~A2q?|CctNlqYySZd*4BHf&D!(X2EAAtT-<qO~yf|kOo*;?=>FK+9k?;#v"
    "QG^6}ya;ivcTp^@{-nBEnr=_Fr0fLz#fz5wetx}ki(f(>snqEHA<pzB{0H#7t%x8$0MjS})iHkM8MW3UO}Q8KE6(rd`+Tkyl"
    "$p(UrdU#Ux8^X|VH)aOaC^Ed8;t6S5aEpu%L<&xODjdG8o!EhVZ;nqX~jD&^^rczi+|XzmePj}MDF6l(!JCV>!N<x%g?Y(V^"
    "B*zY!1CQ%NzAC&Uv1E7*($~+m>X-IlToK=@J%NSX3#)+@4}k^&e_JH}k?vtfBgT*w&IaITyqaTFQg{k6q0u&*x@AclHaPDY&"
    "RLzwc*!o0IZd7Q&|kYIJ}?RD+fi;&gvCh#S*A%MbeoxtN6)NEXif?hVlB4W|(rHxh23;>4c{L^|Pe#kfB@{YquGuD0ybXh&q"
    "WCHX)L2K!WKc9xXd{47t^@t+m?k;iY+5|Ch;<m$H+ukhkvfFAusN3aV_^ZcgXU*b3*EJM%d7eCxokwGq1UgQ{4-*3j32IJyT"
    "0CVCogvWRXWSIg#!gqv26srxC7im_5@*;#kS-F7aei?<c5*g2;@-gUZ&fAb7F)ZicCy$vp3ZV)#0pnbJr46X+hSJ0kVR(sa0"
    "r`Y=wwpNyPcz}Uju44G_WEqxv@^B^5f&u6JpSSt{LWm+g++ci4Zq-Cv@Z;QL4#$d*@DrD95Z#0J3<q$eTcCwn8A~m(h#3F7?"
    "e?+id}3rGT`0e|Ictz$&yL1wp_2^z5DQ0P?pyqGG#tftAB^_cg)@Z5gB0`1;*p$%W-@Vs3^icJZ|EhMEo-mIi_wQ9!-IWgXk"
    "VZ2Gei~M|eOqJxfzmITtTNbxo929f7SKF5z=jLi-UH;e5tQmrTJlz667_Dv{#msCXJDMZgmd7L&6RmSW86_hZIJ&%rnjbZ5P"
    "6xDZx%wQLr+()$(*I0zY%!i-dc!ilArf*bSHKZ7+YsyK>ViKENq_x=x07$U1<sB(p>S*XH=s$QrPhN)wyVuq?{n6iedZP1mk"
    "D5OtmT1A!<5B2@s|MMrjVyE$SIVAX4w44mpd))8vn-Y6%Fy*?M!EW|x{_hCNrGo8r>!}9Z4H=x_>nOU8-U65s&%op7sm{c8{"
    "eGAK5GB`u3XvWxE}HocbFI=<4j1tjmymU@n|cc}WF0}z;oRD~<wWT1i?g1plR^sm#p!7~H-Q)oP`JLdfgWUiB{5tva#~n;Bs"
    ";tp6e7#DvlQ1Qh4*0LE+K{2ASm$;xhAq)TZ^?GDSUDw=XM{8YSX3DM!N&vV}3;5`L@V-4R0-3?PD;3Q+xJUo?TL$)9Y0}LFE"
    "2B`4`(U%$nL-u6Jqfq)_E>&b2p5!FUIM=)Z{+I%DjE8j!*;2s2w+t}#aOd(cxyb8o!`1%RJ5R=PM~aa4ZzBm**D#~=Hx$ID3"
    "j%pRyQw)l<}ZUoQa0>%y+Z{W{-%MRXwP{1d53hsVgn_<k};IrKm`R~lar-*!f(G^6=E!+)YC1H%VP%-~;|BvFI?@B+v@}ZpT"
    "<JmWU9PlkE5E|kK9@*+Qb^=^eLw3(B|8H5(<lcH)NONtlH3&@_6j0?P_-2Q!NzA%5+J!;DdOz8un0GMy{_9YPC^rZfhmgW#6"
    "aY?UaE~_xlYdMB&|Kx{dtCT?#FItY*+0N(l_P|jqL6rFlom;+kNhtc_d~U;)@l=MaU&Vxs^*h@>=5)ZPK1d+<TD&o8EV4u^-"
    "#nh?Niu2>x-yw4!Nh7#WtG#YM|BjIt5QTe(bOPdz1WNIFHcah6p!zBL8OB&oeXD7$6Jr<q}IVo*a@2%tIQUfL_5iH*^Yusie"
    "Vc0abGf7{Dh#8_$QH&HVpxd;!taT6tLD=TQZb3w@F6O+4FgDL$ir4%@sywb*(r&PJeZA0%qpxQ5ev&goI`(wM^NPyHEeNuB)"
    "vAvt=?Fi+IHhY%96$R0&VIw^!i+(Q@HTh1wyQkX>M!z%h7H`>#m9?Km{{@krY8}p9TCZ~T0$=78n1a$(TH7m-IrGCY~?CANZ"
    "1I`%N&W}u;Z*3S`z+md%W<H?~jn_2vXpeJ@hCwHDG67Hvn4m?9*>*3)xnlp{WU{4H!~fqy|6hwCU_|XpMfd<k{isu>m~8T8!"
    "D>;ApB05}b_Eme1^JO`pc{CZ-*-@Gd9C2;I4A(3r@VOBD!_C-jV+}b;{qQdhZ3qvBo)I$;73N|qg`>V9%4k;jxj69TJo)>nC"
    "}7JDbPAP`Y><g_69zW0&KPtgn57SDO~K+8{@v-7V=8M-YiK;UDg#GV%Ok#SGR4yH4oUYfjHdy=9~BqEUsYEk55CcV}K7_#_2"
    "j;3h1mU^rn<(?sGV&GT{n$f^s?R4Sd(121mA;8Z+PrGdcK1<3bwb_y@ebC(f)$IJWpeB1NBfrT7~0?VjHN^U@fbgPP*PK=SQ"
    "BLV%<Ry8A@VA<I0x70xCcm0JovPxU-B#`H5>5{hS#n3FsxZsi;kb@bb7yW3wtWpwdk>a<s*WY)=ooT#YGeQY5e?0c2Q)G+?c"
    "G|eM0Q$CFo_fMBL39v`IZb)PLz!z~6Q|pgrflmRQ$k0`Rhwy3+pG{zKV?xe@Fu>qH9JfANXzWK}juPrFLQ3mbq{1s^a2}Lx0"
    "0Y4a^q>4UQ}ZE1aqdxO!uC0cxtG>#A@{wHIj(##PGruL`Xf9Z{R=qzX{tD%4niDt1{S}X#|07pQ+Pi6{G0<J9ArW{RyP`8Pe"
    "ED`dE&eL*pHs_8Zm`VYI+cwKI3`crx!m={>tYuuo0?92Q0g>rvw@4sX6&A5Ruljc}CJa)g<fW_&;S&Ftq"
)
# --- FONT-DATA END ---


class Face:
    def __init__(self, size: int, ascent: int, descent: int,
                 glyphs: dict[str, tuple[int, int, int, int, int, bytes]]):
        self.size = size
        self.ascent = ascent
        self.descent = descent
        self.glyphs = glyphs

    @property
    def line_height(self) -> int:
        return self.ascent + self.descent


def load_faces() -> dict[str, Face]:
    raw = zlib.decompress(base64.b85decode("".join(FONT_DATA)))
    faces: dict[str, Face] = {}
    p = 0
    while p < len(raw):
        n = raw[p]
        name = raw[p + 1:p + 1 + n].decode("ascii")
        p += 1 + n
        (blen,) = struct.unpack_from(">I", raw, p)
        p += 4
        end = p + blen
        size, ascent, descent, count = struct.unpack_from(">HhhH", raw, p)
        p += 8
        glyphs = {}
        for _ in range(count):
            code, adv, ox, oy, w, h = struct.unpack_from(">HihhHH", raw, p)
            p += 14
            glyphs[chr(code)] = (adv, ox, oy, w, h, raw[p:p + w * h])
            p += w * h
        assert p == end, name
        faces[name] = Face(size, ascent, descent, glyphs)
    return faces


FACES = load_faces()


def text_width(face: Face, s: str, track: int = 0) -> int:
    adv = sum(face.glyphs[ch][0] for ch in s) + track * 64 * max(0, len(s) - 1)
    return (adv + 63) // 64


def draw_text(c: Canvas, x: int, y: int, s: str, face: Face,
              colour: tuple[int, int, int], track: int = 0) -> int:
    """Draw s with its line top at y; return the pen x after the last glyph."""
    pen = x * 64
    for ch in s:
        adv, ox, oy, w, h, data = face.glyphs[ch]
        gx = (pen + 32) // 64 + ox
        gy = y + oy
        k = 0
        for yy in range(h):
            for xx in range(w):
                a = data[k]
                k += 1
                if a:
                    blend(c, gx + xx, gy + yy, colour, a)
        pen += adv + track * 64
    return (pen + 63) // 64


def draw_centred(c: Canvas, cx: int, y: int, s: str, face: Face,
                 colour: tuple[int, int, int], track: int = 0) -> None:
    draw_text(c, cx - text_width(face, s, track) // 2, y, s, face, colour, track)


def wrap(face: Face, s: str, max_px: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in s.split(" "):
        trial = word if not cur else cur + " " + word
        if text_width(face, trial) <= max_px:
            cur = trial
        else:
            if not cur:
                raise ValueError(f"word too wide: {word!r}")
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_block(c: Canvas, x: int, y: int, s: str, face: Face,
               colour: tuple[int, int, int], max_px: int, max_lines: int,
               leading: int) -> int:
    """Wrap and draw a paragraph; fail loudly rather than clip. Returns new y."""
    lines = wrap(face, s, max_px)
    if len(lines) > max_lines:
        raise ValueError(f"{len(lines)} lines > {max_lines}: {s!r}")
    for ln in lines:
        draw_text(c, x, y, ln, face, colour)
        y += leading
    return y


# ---------------------------------------------------------------------------
# The day's stories.  Headlines are kept word for word; each summary is one
# sentence of what was reported, nothing more.
# ---------------------------------------------------------------------------
STORIES = (
    {
        "icon": "jet",
        "accent": RED,
        "tag": "STRAIT OF HORMUZ · DEFENCE",
        "head": "US F-16 goes down near Iran, pilot rescued by drone boat",
        "body": ("The jet came down off Oman near the Strait of Hormuz; "
                 "the cause is under investigation and the pilot is "
                 "in good condition."),
    },
    {
        "icon": "satellite",
        "accent": BLUE,
        "tag": "SPACE · SECURITY",
        "head": "China fired satellite weapon at missile in space test, sources say",
        "body": ("In October an orbiting satellite fired at a missile "
                 "launched from Earth; whether it worked is unclear."),
    },
    {
        "icon": "blast",
        "accent": ORANGE,
        "tag": "RUSSIA · SAROV",
        "head": "Blast at Russian nuclear research centre kills 5; no radiation risk reported",
        "body": ("Officials blame a gunpowder charge in a munitions "
                 "workshop and say radiation levels are normal."),
    },
    {
        "icon": "island",
        "accent": TEAL,
        "tag": "INDONESIA · PAPUA",
        "head": "Papua riots in Indonesia kill at least 62",
        "body": ("Police say 39 of the deaths were in Wamena; more than "
                 "11,000 residents have been evacuated."),
    },
    {
        "icon": "globe",
        "accent": GOLD,
        "tag": "ECONOMY · DAVOS",
        "head": "Lagarde elected next World Economic Forum chair",
        "body": ("The outgoing ECB president is due to start in the second "
                 "half of March, pending ECB approval."),
    },
)


# ---------------------------------------------------------------------------
# Icons, built from rectangles, lines, discs and polygons in an s-by-s box.
# ---------------------------------------------------------------------------
def P(x: int, y: int, s: int, pts: list[tuple[float, float]]) -> list[tuple[int, int]]:
    return [(x + round(px * s), y + round(py * s)) for px, py in pts]


def icon_jet(c: Canvas, x: int, y: int, s: int, ac: tuple[int, int, int]) -> None:
    c.rect(x, y, s, int(s * 0.62), SKY)
    c.rect(x, y + int(s * 0.62), s, s - int(s * 0.62), SEA)
    for i in range(4):  # wave crests
        wy = y + int(s * (0.70 + 0.07 * i))
        for k in range(6):
            wx = x + int(s * (0.05 + 0.16 * k + 0.05 * (i % 2)))
            c.line(wx, wy, wx + int(s * 0.05), wy - 2, 2, WHITE)
    # the jet, nose down, trailing smoke
    jet = [(0.62, 0.08), (0.66, 0.20), (0.80, 0.30), (0.80, 0.34), (0.66, 0.30),
           (0.64, 0.40), (0.70, 0.45), (0.69, 0.48), (0.60, 0.45), (0.51, 0.48),
           (0.50, 0.45), (0.56, 0.40), (0.54, 0.30), (0.40, 0.34), (0.40, 0.30),
           (0.54, 0.20)]
    for i, r in enumerate((4, 6, 8, 10)):  # smoke trailing up from the tail
        c.disc(x + int(s * (0.44 - 0.07 * i)), y + int(s * (0.15 - 0.02 * i)), r, (0x8E, 0x8A, 0x84))
    c.polygon(P(x, y, s, [(px - 0.18, 0.60 - py) for px, py in jet]), INK)
    # parachute over the pilot
    cx, cy = x + int(s * 0.74), y + int(s * 0.18)
    c.disc(cx, cy, int(s * 0.10), WHITE)
    c.rect(cx - int(s * 0.10), cy, int(s * 0.21), int(s * 0.10) + 1, SKY)
    c.line(cx - int(s * 0.10), cy, cx, cy + int(s * 0.20), 1, INK)
    c.line(cx + int(s * 0.10), cy, cx, cy + int(s * 0.20), 1, INK)
    c.disc(cx, cy + int(s * 0.22), 4, ac)
    # the drone boat
    hull = [(0.42, 0.62), (0.96, 0.62), (0.90, 0.72), (0.48, 0.72)]
    c.polygon(P(x, y, s, hull), INK)
    c.rect(x + int(s * 0.62), y + int(s * 0.56), int(s * 0.16), int(s * 0.07), ac)
    c.line(x + int(s * 0.74), y + int(s * 0.56), x + int(s * 0.74), y + int(s * 0.48), 2, INK)
    c.disc(x + int(s * 0.74), y + int(s * 0.47), 3, INK)


def icon_satellite(c: Canvas, x: int, y: int, s: int, ac: tuple[int, int, int]) -> None:
    c.rect(x, y, s, s, (0x1B, 0x22, 0x33))
    for sx, sy in ((0.10, 0.12), (0.30, 0.40), (0.85, 0.10), (0.55, 0.22), (0.15, 0.55), (0.90, 0.55)):
        c.rect(x + int(s * sx), y + int(s * sy), 2, 2, WHITE)
    # Earth's limb, clipped to the box
    ecx, ecy, er = x + s // 2, y + int(s * 1.55), int(s * 0.80)
    for yy in range(max(y, ecy - er), y + s):
        dy = yy - ecy
        half = isqrt(er * er - dy * dy)
        x0, x1 = max(x, ecx - half), min(x + s, ecx + half + 1)
        c.rect(x0, yy, x1 - x0, 1, SEA)
    # satellite
    sx, sy = x + int(s * 0.25), y + int(s * 0.22)
    c.rect(sx - int(s * 0.07), sy - int(s * 0.06), int(s * 0.14), int(s * 0.12), (0xC9, 0xC4, 0xB8))
    c.rect(sx - int(s * 0.22), sy - int(s * 0.04), int(s * 0.13), int(s * 0.08), BLUE)
    c.rect(sx + int(s * 0.09), sy - int(s * 0.04), int(s * 0.13), int(s * 0.08), BLUE)
    # the shot, dashed, toward a rising missile
    mx, my = x + int(s * 0.74), y + int(s * 0.52)
    steps = 10
    for i in range(0, steps, 2):
        ax = sx + (mx - sx) * i // steps
        ay = sy + (my - sy) * i // steps
        bx = sx + (mx - sx) * (i + 1) // steps
        by = sy + (my - sy) * (i + 1) // steps
        c.line(ax, ay, bx, by, 2, (0xF0, 0xC2, 0x4A))
    # missile climbing from the surface, with its trail
    c.line(x + int(s * 0.86), y + s - 4, mx + 4, my + 10, 2, (0xB0, 0xB6, 0xC0))
    c.polygon([(mx, my - 10), (mx + 6, my + 2), (mx + 2, my + 12), (mx - 4, my + 8), (mx - 6, my - 2)], WHITE)
    c.disc(mx + 3, my + 13, 4, ac)


def icon_blast(c: Canvas, x: int, y: int, s: int, ac: tuple[int, int, int]) -> None:
    c.rect(x, y, s, s, PANEL)
    c.rect(x, y + int(s * 0.80), s, s - int(s * 0.80), SAND)
    # starburst behind the building
    cx, cy = x + int(s * 0.62), y + int(s * 0.38)
    pts = []
    for i in range(16):
        r = 0.30 if i % 2 == 0 else 0.15
        dx, dy = STAR16[i]
        pts.append((cx + round(dx * r * s), cy + round(dy * r * s)))
    c.polygon(pts, ac)
    c.disc(cx, cy, int(s * 0.09), GOLD)
    # research building with a row of windows
    c.rect(x + int(s * 0.10), y + int(s * 0.46), int(s * 0.62), int(s * 0.34), (0x6E, 0x6A, 0x63))
    c.rect(x + int(s * 0.10), y + int(s * 0.42), int(s * 0.62), int(s * 0.05), INK)
    for i in range(5):
        c.rect(x + int(s * (0.15 + 0.11 * i)), y + int(s * 0.53), int(s * 0.06), int(s * 0.08), PAPER)
    c.rect(x + int(s * 0.36), y + int(s * 0.66), int(s * 0.10), int(s * 0.14), INK)
    # chimney
    c.rect(x + int(s * 0.78), y + int(s * 0.36), int(s * 0.08), int(s * 0.44), (0x6E, 0x6A, 0x63))


# Unit vectors for a 16-point star, written out so no trigonometry is needed
STAR16 = (
    (1.0, 0.0), (0.924, 0.383), (0.707, 0.707), (0.383, 0.924),
    (0.0, 1.0), (-0.383, 0.924), (-0.707, 0.707), (-0.924, 0.383),
    (-1.0, 0.0), (-0.924, -0.383), (-0.707, -0.707), (-0.383, -0.924),
    (0.0, -1.0), (0.383, -0.924), (0.707, -0.707), (0.924, -0.383),
)


def icon_island(c: Canvas, x: int, y: int, s: int, ac: tuple[int, int, int]) -> None:
    c.rect(x, y, s, s, SKY)
    # New Guinea, simplified: the bird's head in the west, the long body east
    land = [(0.04, 0.38), (0.12, 0.30), (0.20, 0.33), (0.22, 0.42), (0.30, 0.40),
            (0.42, 0.44), (0.56, 0.46), (0.68, 0.54), (0.80, 0.62), (0.94, 0.70),
            (0.96, 0.76), (0.86, 0.78), (0.74, 0.74), (0.60, 0.76), (0.48, 0.70),
            (0.38, 0.62), (0.30, 0.58), (0.24, 0.52), (0.16, 0.48), (0.08, 0.46)]
    c.polygon(P(x, y, s, land), GREEN)
    # the Indonesia / Papua New Guinea border runs north-south
    c.line(x + int(s * 0.60), y + int(s * 0.44), x + int(s * 0.60), y + int(s * 0.80), 1, (0xF3, 0xEF, 0xE5))
    # marker on the highlands around Wamena
    px, py = x + int(s * 0.44), y + int(s * 0.54)
    c.polygon([(px - 9, py - 14), (px + 9, py - 14), (px, py + 4)], ac)
    c.disc(px, py - 16, 10, ac)
    c.disc(px, py - 16, 4, WHITE)


def icon_globe(c: Canvas, x: int, y: int, s: int, ac: tuple[int, int, int]) -> None:
    c.rect(x, y, s, s, PANEL)
    cx, cy, r = x + s // 2, y + int(s * 0.46), int(s * 0.32)
    c.disc(cx, cy, r, BLUE)
    land = [(-0.55, -0.55), (-0.15, -0.70), (0.05, -0.40), (-0.10, -0.05),
            (-0.30, 0.10), (-0.20, 0.55), (-0.45, 0.45), (-0.70, 0.05)]
    c.polygon([(cx + round(px * r), cy + round(py * r)) for px, py in land], GREEN)
    land = [(0.20, -0.60), (0.60, -0.45), (0.75, 0.05), (0.45, 0.20),
            (0.40, 0.65), (0.15, 0.40), (0.20, 0.00)]
    c.polygon([(cx + round(px * r), cy + round(py * r)) for px, py in land], GREEN)
    for f in (-1, 0, 1):  # parallels
        yy = cy + f * r // 2
        half = isqrt(r * r - (yy - cy) ** 2) - 2
        c.hline(cx - half, yy, 2 * half, 1, SKY)
    c.ring(cx, cy, r, 2, INK)
    # the chair's seat: a lectern below the globe
    c.polygon([(cx - int(s * 0.22), y + int(s * 0.82)), (cx + int(s * 0.22), y + int(s * 0.82)),
               (cx + int(s * 0.16), y + int(s * 0.94)), (cx - int(s * 0.16), y + int(s * 0.94))], ac)
    c.rect(cx - int(s * 0.03), cy + r, int(s * 0.06), y + int(s * 0.82) - cy - r, INK)


ICONS = {
    "jet": icon_jet,
    "satellite": icon_satellite,
    "blast": icon_blast,
    "island": icon_island,
    "globe": icon_globe,
}


# ---------------------------------------------------------------------------
# Layout.
# ---------------------------------------------------------------------------
MARGIN = 36
INNER = WIDTH - 2 * MARGIN


def draw_masthead(c: Canvas) -> int:
    tag = FACES["tag"]
    draw_text(c, MARGIN, 22, "ONE PAGE · FIVE STORIES", tag, MUTED, track=1)
    right = "SATURDAY EDITION"
    draw_text(c, WIDTH - MARGIN - text_width(tag, right, 1), 22, right, tag, MUTED, track=1)
    c.hline(MARGIN, 44, INNER, 1, INK)
    band_y, band_h = 50, 84
    c.rect(MARGIN, band_y, INNER, band_h, INK)
    title = FACES["title"]
    t = "WORLD NEWS — 5 DECEMBER 2026"
    ty = band_y + (band_h - title.line_height) // 2 + 3
    if text_width(title, t) > INNER - 24:
        raise ValueError("title too wide")
    draw_centred(c, WIDTH // 2, ty, t, title, WHITE)
    c.hline(MARGIN, band_y + band_h + 5, INNER, 3, INK)
    c.hline(MARGIN, band_y + band_h + 11, INNER, 1, INK)
    return band_y + band_h + 26


def draw_tag(c: Canvas, x: int, y: int, story: dict, num: int) -> None:
    tag = FACES["tag"]
    label = f"{num}"
    c.rect(x, y - 3, 22, 20, story["accent"])
    draw_centred(c, x + 11, y, label, tag, WHITE)
    draw_text(c, x + 30, y, story["tag"], tag, story["accent"], track=1)


def draw_lead(c: Canvas, y: int, story: dict) -> int:
    h = 268
    icon = 236
    ICONS[story["icon"]](c, MARGIN, y, icon, story["accent"])
    c.frame(MARGIN, y, icon, icon, 2, INK)
    tx = MARGIN + icon + 26
    tw = WIDTH - MARGIN - tx
    draw_tag(c, tx, y + 4, story, 1)
    lead, body = FACES["lead"], FACES["body"]
    yy = draw_block(c, tx, y + 34, story["head"], lead, INK, tw, 3, 44)
    c.hline(tx, yy + 8, 60, 3, story["accent"])
    draw_block(c, tx, yy + 22, story["body"], body, MUTED, tw, 3, 24)
    c.hline(MARGIN, y + h - 14, INNER, 1, RULE)
    return y + h


def draw_cell(c: Canvas, x: int, y: int, w: int, story: dict, num: int) -> None:
    icon = 112
    ICONS[story["icon"]](c, x, y, icon, story["accent"])
    c.frame(x, y, icon, icon, 2, INK)
    hx = x + icon + 16
    hw = w - icon - 16
    draw_tag(c, hx, y + 2, story, num)
    head, body = FACES["head"], FACES["body"]
    yy = draw_block(c, hx, y + 28, story["head"], head, INK, hw, 4, 27)
    yy = max(yy, y + icon) + 12
    draw_block(c, x, yy, story["body"], body, MUTED, w, 2, 24)


def compose() -> Canvas:
    c = Canvas(WIDTH, HEIGHT, PAPER)
    y = draw_masthead(c)
    y = draw_lead(c, y, STORIES[0])
    gap = 32
    col_w = (INNER - gap) // 2
    row_h = 282
    for i, story in enumerate(STORIES[1:]):
        col, row = i % 2, i // 2
        cx = MARGIN + col * (col_w + gap)
        cy = y + row * row_h
        draw_cell(c, cx, cy, col_w, story, i + 2)
        if row == 0:
            c.hline(cx, cy + row_h - 16, col_w, 1, RULE)
    c.vline(MARGIN + col_w + gap // 2, y, 2 * row_h - 22, 1, RULE)
    foot_y = HEIGHT - 34
    c.hline(MARGIN, foot_y - 8, INNER, 1, INK)
    note = "The news of Saturday 5 December 2026 · drawn from scratch by main.py"
    draw_centred(c, WIDTH // 2, foot_y, note, FACES["tag"], MUTED)
    return c


def main() -> int:
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    data = compose().png()
    if len(data) > MAX_BYTES:
        print(f"image is {len(data)} bytes, over 1 MiB", file=sys.stderr)
        return 1
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "entry.png")
    with open(path, "wb") as f:
        f.write(data)
    print(f"wrote {path} ({len(data)} bytes, {WIDTH}x{HEIGHT})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
