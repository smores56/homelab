#!/usr/bin/env python3
"""One SOPS policy for the central vault, boot-output index, secrets check and drift guard.

The recipients below are the canonical set, and this module is canonical in
homelab. `render` writes a repository's committed config from them;
`check` is keyless and fails when a ciphertext, a rule, or the config disagrees;
`rekey` is the only mode that needs an identity.

The machine identity is deliberately in the central-vault rule: one unattended
reader boots the host and applies the tenant. Narrowing it is a future design,
not a comment in a file that the rule contradicts.

The module also renders the boot manifest and bundle list from
`units/secrets/state/index.json` and docs/secrets.md's generated table,
validates the index against the central vault and manifest without decrypting,
and runs the keyless drift guard. The server image no longer carries this index
or a rendered copy; `boot-secrets render` projects the indexed boot leaves into
the host-staged age-encrypted boot bundle.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import io
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import TextIO

ADMIN = "age1pq1m2q2dh463luvycy83w0eeuftkq26jkvc04qmsddf27d2s9dsd6ttwl64sgyvn9xmwgluxcz27v2fxuq20suev3wn5ax7235gh0uragfgdrqkx557pg6ncrzkqwahku6mrnkn2h9amyzverq7kqgkvw3rel9ttgpsmszwj4ckssdtj4ljf4t6v8vsyf70paj5vnwzdpv5dnhxfjydqd4235cynau5jj8sd3d9nxu7qukd67xvkt6v9e8qtj8jzgtjedr4d25t8cf2gxqf985y2ugd4q90jfkzrxkg4hkydwyeftnhu4d64dpke85x6f3melqz25l36dqrj6n20nqkyn2r07sjqe2y6xtv4fshl29p0re2n5tv2kpfwcgkyu4aetsnctzez0kzsu4hrj307u6yc9cq793h8te3pjevwd79jlqr5fkre8h55zpz5v70gafqxt9crvvf3625pj372eck7uptze2nlyrg3d9v9r8mjme676ssvwwf4lvghfxnxcvwgj5pg0xpq7jv59njeft9r8a2c4hdcv0uhjcpy64qwj0fkq4anz6lf9auxkjkp55hcnxk5jk5pwu2fjtwte2w9yu24p3tegcty5x4evp08eqz5p2hgk7gcu0nk2hkzx08lq3ss9gsr7yfv0wkcwyleq3vfw97x7r8qhzrvz4hcz4xcjxxvapqqqaqltnx9rsgcdkuzu8knxjm3vxp9fs2v6pd3vsv5g3yc9n58mq52sy5y20pkln2sauu6q5wvca29x0tyvjupz54wzmt5cde4s4tx3ck3jnskuht9stpw7mzfsm6yp7599f0v7ya4x53a4rwrxwpqs2mz7d5rxt7pwhl7uzsdjncxr9jqezwkys2ftz427dsvscefqejgu4y5hfrw6etzf6t5ky6zhep89kg5s8ec7zh4sfm8mt27adrf0her2ucgfr29crq6358z7yvyaepdw5cx4wkkevcsp5hj5dnrq6zcxgzs4cruhyph3gj2j4z2z7dtwdncx6rdsqtp23s2235zpzlvnfgsvdxggccmk5888lt5hrg42r92avclvd4eyy5jyw40mwrjawxlvq4pyphd89uslgx323w2dgp3ysuzasuuqz2vdwfn72ng0z4hs47jlq7yw4sw2sy27gmgt3jqyvx89gd7g2hfhcf4p2ly72lj5vltdr8w5eydjv3cxtgwjlsds098hr9f7ph6alhcdm3qhuleglczyp968wfum25dy8nsm73c5utlw2xx0ekexrs4f3wy5yju4sxk0ygaumu4xdvr4tqtnflss0lzpdjpny96gfc2wypc0djcgna5qa680euufg6kg0rjvsndsguvz9ch2s3u58rrxs8vw76zv32zzahntuyugdtn9vsz8wa9xte9jtnw842xdqfk9h4pz2mcf73qdv8m74tc8qgnfjttnrprqhs2fv3657zwrz2dngr8yrag4h3g33a2wthhj83zedvcwc3tpr6tuye69xx9dy325nrjta5ryqh4xs79fm2ctrvgrfs5kpvdz8zjcqkf4gfs4trnsuttdvd8303tmyq5at42ylczck7sn55fx2t3wm7n02pv86u93dcz2vmvx00sryc0gug00ce596r39w2zfcvkgsgsrfu6gczdawdr2jdwq8hsyaj9fd530tg2cdkyvsky6v428rzpyeudp3y9f524dhkh99quue90tmt0hcmrt82hnya7ure04k2qn3uvv9kc69xqrxxwu9jd6ya2aehqkf589w5gv9jyly4m8zjv4srcy0xc24a3q4raqsetxtwm5djy77ufjap22wh4j63h56ypf4g2jsmnx7nfnlcmyptwrxgdfqmqu7wueky28wf0v3uk4c9lx40d07da2d0q8tulal0cp85n9pzefde2cuyupvsnf73unzug5ag4e7y"
MACHINE = "age1pq1vzwy9sn8svp2fje3mz9hkwv09966d2veye3rcs3t656vwk43f8n5zt8v8a5lpyntms9ngwm5wm6gq3u8evhcjl06qafhlepr6vqjqk3jsx0c3r4lwuc54pzgfpn2rlnv9078k99nmtp9cewxmmvfugzjs24lxjsse2qv8ydsvda2tcd2hr27zua74jpczasqdkttkfh9engs5vvgm26ndlq5aqapc93xrvq7j5havtpkvjd3xd6c46p2t6xyer4u62m37fcf6c6mh4sxr4ueh08pq5nepuya54v20hn6pv8ejn3x9f7r62k06hsj80trjslhj8x2pdkccfykxg3jmj8qrew3xur5vf8fncyh68nyfg5fjf0pdf9g7ewq9ptdf03mlfazdpdm2475w95279y52yg5sxz5vp0pwajjyucf5xmn5x4yd6wqgydg898q679k35pme2ehtvqrd4kufvv3cv0jvual4tp5rkktehzskjf6p3eymcs3gjj5saesq685d8y5tgqycu6wnsmna925t08egnnxew0vnm94jyv6kucppywsgjkcklx763qfhzy565wfegyngxdlewyk054gepn9y64f4cxgy94d4d2rtdt0lztsnqezr20hrv073tygz26hdvs9xhs8pqpjhwr7zc7vtvz5gnake7sh903qc0tqtv7fqe5mr3tut7rc9wuvjrc9gel7vf3cxx24p6cuhdsdvpt9fg8r2u9jmyq3unxjcnqjk67ez57cs2uc6mkqh2968rvxwt2vw2vcnzch6w3807ssnxdls3n4dz4wm5qvdzdh6gj4r0jxe9a563w6f2k26tmjdyyg0urqs0mxfp872vqdxycyy90yxrhhxwax69enhdkz7yrk77nfkhxl0396g29vyudl6ut3z3zt4d8hqmc9hgpd3jnqj35x8t46d509rv667wdf37qlu2ypg43vzxs9qyzpgphtma62f9fra9tye4sn9frspwfau7s3r0w83f39ymew32kndj6538q93rd5h67ycwyr0vrr8swls4npr6pyyuu3evml27x7mzfkrxsnw96gne8qsk57w3yygfhsvnzr369xadu3vmw7vzkklxr00wd4kx3s5usn36j7c98q3s4qqqzl54j28ssgjfzhgzydvdrux39uplc6zhvgzfmp8xr3tqxsat9mcczmw6mfsrp9syhn43989wex7esfmw3kwgwswddugdx2sa30j34ynznuwd0hy6lqhfvu247v3ndclcferqf6z3y52cvddecrfdrfgcjvpsht559hdzzwpdy8r6e8fxuyzdag4quuyz45ku6qekeya90hh9vtj3ka57z5csjamag32a5ys0cmvyqp8jhv60963htqsryry2xapzsva9w4a6uvsue2zt8x4vl0qt8n6ury92yp34vtluxffzqn4v9jpvsuakcdzyd4jjyj4sg4krvl7j87fwg92ce4pzxural74rzujj5zee97929zfugxgj2mcu8yy4xf4g9whumf78k42uquq89kujtg0xu8dqqru5xu4y95kkhxeppsvummv8xq985p3ce4eqhlskquzuwzwpe4lvh3n8ky8pvadg5vds32ee2kgfnk22uqy297527t33kre5r2h7729xcmwqepgayuqfkxts23m56qqr5ynxzudw0mqmpce86vtv4rgsk58rcqq9lze3v0rtuf44m4plxuwex3e9k4f3v364p89za407j0pg5cs20stsv8t8cfda69wt6fjjuusgnatqn8z6rq9zd3vvyrpzc4lx7eas2f23r6lv2cktdjdwn97ypgy04vcahzr555mhq69pexdy9pmkrenhpvzn6p5647sk6ca5z8qemhl6ynuvp7jjzgyl96pj4jrdv2g0se7a06mq2lsc5lw95dld6fg5uxjn3x"
YK1 = "age1pq1pme8znd8gnkgdvfs0dmvg5zv94sr3qrxj3pdex04ad7njeu4grz5674gjgh392gtysf6par7yypp8gdqg7qn9ff29zyls4gaweatjaegqk8lt03kqptjjw97hskf720424jqrs6h00zd34a66arpahnf3uldsd3vpzudrp4wckm4lzmy2cflvxpmy6m87aafm8sxesd62km2wyjwvxfar23g2y33eg26z20d2vpwrdtcj5nkwfefps96eustz7a2nv69evfczewv73kf93042z7mjqj0l6vzl3ufdvstnwtxexxeax8vy5t9ykeqk3fnkc4ewqppzqkmp3n2enmeme45jc4a4jz4rsj82cv7zc9323nrk3ucv20g7gv225nn6k7tqc5ysn67yp2dskxvkvvm4nves3qx8nu8ng8scalq64q5jwdpxj6hpchwegtwv6jsws7rlk5hd6gt8umd2ujrvqdxl3g0vagjgw9zpekhs3aha360p5pmpd2pqfyuj0q2cfuqaqvc0s2f6m6s6ffxjj9de9rmpplveznjcvvnvxwr05ngzdlzka4wn22jgq5hapdxzwla2j2pwc3tdjkf4pgr4nfywa2kq8qtuxh9fgqpd5sgv26y26fdc8zrxgldusuvrmdv3tv8nd36wd7nu433d2anzkyse8jv39jneqmdczjy6cv6c67zuurz5wchjv3zzzytcdyln7p80csrt4c78sm0p9vndsjjmz420h99qp4e5ahud96k96n7xs3ff9eq5yq78vj36z7ff6jnghy2tj7cqwx3dphs437w44gyxr5ez5muv5qnrn8dqs0x6vuuncw9gh0j89fu3ww20xxna43t67uhhucjgdt8tfkx6ytwddk0qquvtnxpcsfes77k0fjmamz83sjy50zhytkrggg22vejety3042gzkgz49rkqj259yggy0xfnfwyvvkt5xvrge0j4xzfv956v83ndcv5trwcyayqfv80c8ptpgmf9g82jkjlj9sr6qry23e3yhsft5m4segwyqntrwqk9dymp6px0zqpnghjw66nsj604p4h2rzy8khjdheknjkujv9r954d9rp6w8cjvhpqjeunu6dul9vq85k9279h2atdx4mqsksjdq6ckq3jjh45wvc58jcqcpu4k4jvx6wfuhk6z56yeptcge6d6wpkz2pcemkggrflhxd3e88wdetdclgjc7wjd0hzwukzwnzxmkryrmepnt5q0ck8jpvvarqwf99svh49ph3pv2wp2p8v7sdhnd9wuzvgl9vu2554gmr7mdq88zzxw8uc955szqdu4wm69xxjr2dml72gsc3u36sgcg7qlvgkvesls5fymz2zp0rvzz8cx9g6mc3s8e655e048gnpr8lqcp68gw55twmn05a53v8qk5ac4patx4glvjvt5myqc2zpnz79749ftlz02vvqlwkxwdqttv93dplhql9k5r23w6vzqr4rtyte69u0h4zex56upkm64flsje5cmwffzzfrw0dtprtf9mhe2t6has65fgd3xx2snzdn0t4xtj8hf3v3p8q2yq3jqvjfktl54f08dpsjxd2pgatk3mh9gt35gjdcj7kzawtylpkp36ccvypw42f9us6ue7z9sh9pf5nc40hry5p8czyzesfqrm9pevskz6nyyl59c4zs45ykw5vyq88ff4hzqu6fngwz2prqjjuxpztt5tf9xmugxwmlwuvnckesstmt24yftr205anpwkjcrzjns96g4p7m9gm00waajpd390z35e8vyskqdpyy0rpt6q6p0m4x6tue8dxgfzfuqssdgmrjuc93h2ef7947yhq9yl49ptqsdschrq82kadm038sqxfutgg4ydpyshrfc49q64ry2q8ql0n8tsx0aczeqf8qm2me02hzg3rfvv3j25ps"
YK2 = "age1pq184kfgqhrnyp3zhrx8spy3e2gjdm4f6ttgu2vqq999s3xwzjt6zmttwsygjttnr225qletrqad6urd5wkd4wd2hamvjzndeck43z2kkzhs2x6rze73dklrd3exgwpt9mf4zc9vt6fny5dv233n9u37lzcvcz8qrgxay7kwdvdt7xfc8zydy9eyskff2lugjv2yqepp4rkvpkh0vpptdjdrjtprfkvqm4p3ful90jhvj5r9dx8gamvgglg24sjhwhdtdh0p4es6p6cqws6dujhg6qcg32f0u7g2p4s57xm2ex5v4c7jq9c9z9key2xhj9ud7puyvtmn3a2tszd46j8snykrhxsytezs9ct3xk0ngqtpdpyj44w0vf35fu354a85hdf4er42te45m7xcsza63nllhkzaaass06evu6wgppjpe97gtvya668rt5skreaxf95z4jzqy282re9jhqgzqguusdrwgdv6ct85u2x38eacmv4eysdl9dzrtg2tq040sffgud7w5ra6usamc3q7a4eceg84fng0pgfepn7r7drp2a2eq6cgvf5cx7hn5r94gezy2fhwzr0g566ju8xt9gzleszugk8t0ae0f0ts4wqzyvq3crfv5qexe77wqujtphdrfptzl9943qrgct84xfj6djwxf2g96xrvhkf0zjptdvq2ag05suscxmfggzh2ldghp5dm3c4rzk9ltjmyrpu3n6rp9s9yu5mpp4z8ep8pmqtdak6wzl9t89gawdtflq5ny2n58adfplkfye57qsc8lnmgkz3wcy999xdy4zwk3wqgvd5ca25cdvqj0s62wrx3qen005nvzg8f8aekdy4xjh72kmnshwtg7pjete2ttl5g32ftekxqcnpxxpvdfg5fjyvzkhce6zq2ayja9nn52e7c69u6erhehyff9c4a5e9jx4msswrz0yvlya2lvshl05h8sxxfqdcad2lm2gzxp9x2w85nq33zmg9u9es4kmak4zkrxse23uxc2gr7s04wp3se2pgun04ged3vy5q3dhmgwpcj75erceffj4fz6sdup8a7pgd88k2zck38gx5ja582z8c20zv3eczwkshs32fysz2z9656nrn42gk7dtjhgu2vnv25dec5g3jy5mg6m9h80l5fq50pgp2cs5euraexdk5pzux9vmfrx3r4zxy4qr5yyeyp5plj5937w5h0ee59usjt4kj0vf5km49z78mm3gxv7v2el3gdxvf5qw0r2k0qcshpv3tm5qqevpkztg459ywhdyd8z2nsyng3856w8s652ekwg6dzy6rwq09r3yqyzp39gj3xduft2kg9elsfaewg053wsawe4pjnmgrd36x8z5jvj62wagnz25a7f4r3krhqp22nv6z23rl3s95nnd8fuumjplh0jpghxvs5zfy6vf4mq8nytvw5wzn5pky3w5ecdn9jvscf2dznzdmngjjuua3xqmmx4jzhsxz82fg2qqv8c5fzgjyatze8c3fq068d3g3fz2km8es6586cll7cp7k3ygkz7xper5990pxy20n2ax05yke467w3ndcecas2mmjd3xyhzxasfggz7jex2hfjysf2wr67dgxtjqh7w4853snjz6rcl3624uapgsj2hwvzce8cewfwudprtp0jaskxl2es8qt2xvntry6wy0naf3v90ynfn8yefstsq5cwz0drg9w59cmre3kjw6qrsmcrzt3u6jwuetu2xlv2rmp8nkcwa7a5dfafxu892cp4mphessaj0xzmsaq34c6eeh5w2pfqhujdz8v22m62l6yw4suk59lxcz7740jfvrvhxtt5nr04wst688vsym7ejmqdnx3vkex0jhpd57vaym7gx6z83afz22e9nx7e30k8ha539he72zqvj84kpfu9q5m74uusx7yxqqnqav9"
YK3 = "age1pq1fkfzs33r9pen2s33ysnx38qy35vtpwrh36w35dlkusv53cuh9ddgscyp4dqr2kg6mqqk78qfwdjhrwnxyedqzm94kgut637d37guwj6sy80ckl34s3d0rvs4j8wxu6x34zxl0zga9zgznxsmctg4jkwpqj2nh25h6mqz0u2hv56xal6ysc5cxp6y08q5vkn2nka2ccvhjahnpnuj3z0jary0u0e353yrzddlsfcquzwhwwrnu93j7esnvkv7xrxnvu7jtz46qv4tqhm50ax0f9azhr9zu722uy2kupkjfacxf2unyl9a0ve3m8p92vyg9per2ftwj7ecqf6w7txq6zaejcxwwxjtszscdpqqxqyzmkqucjeex0nc5f4eauuxlz948zdhnse2v23p9z3skewga94e9kwe8lg9f9u6wem9kea3uq3cn9u3wqtmj8aecylt725x9v6satp95amm540ta377rvan2272ds7xhg7uetkh3vl809ppcn554pf8z38g8t6q9tpe65v8thpu96jj9n57e38scsjpn4m473ry3m25r3pa3xcluzz8jc3zt5ytpasyqzkzg2yrvqucuqwsm4pc4tsnfngjycnq22hl8q2p0jgetqpqfm5sy3t4q4x0cev9xtvq3xat8mf0wl46hvud8a2zmv342ms9e3dzgzh5gh8tk9pg6je3cwse0ffmhy9myql9vaxf7p4vwp4cpr4rrnvjzphwgeg39kth8vqe0xek2f8kp2q09jxdxcfg7vakt9dsr0ayzc238desgdeqa5quds0f286yv98x2wzxch46x6drtdvfn2fr0j7r87cyrn6v7lrexnr5jljr2wh50a9899uu0e9gs66dz2rrc4jz6s92ryzcxtuf8cdvpfhx77p7fem2d7nnv6qyn7ukj9t07z7eqeuap02m0qrvfn0nyc3n3whj5f3xjczr0hv89cer2eau4vukeqe8tpecn5qnxg7afwp8026ep9wxl6djvslnzaj5xv9ymzwznc2vtxqepprchcn43802lg5qchzsh2ztvv9yrgrxwnfvupkm4fra4ety6we6t0mz5tah8dhjsu4uc7vx5qlrwglwfq23x2gu6k5jzed2wggxjvndft589pljuu2h3n460wm9hn4kcme428pzc4eyq9uyjjfh3g7mcydy3vphw995yttvlt384hxry3ymgyzw97a7fnygjqeny6uz5pwd68qju968pmqh6n53w6l5x8wlqy6q9lr977u9483x45f3kmz0609t7eq8zxute24zqfu2hrg6hfuq943rtaazwe5v5jk73nh3xwzr8juapun9wnsng6j9epl33fvcvzer4ssy3cde04n9fqsr2vdgny4gyy4h7zves7kdq8gxxu3092q56k9f3u43ffatqyecvysdlarvuls3r0f65njntf5a2cz77pd3gd9n8jksy8ja02lnjuela8z5t6t3h88qyvl4vcl900x6rg29vy3qe66zqgn2r8c8lskx7cj6j0fknyr23gqw93k76vn6kksacd7tvz2938ysznywnqa0cup5mx63ff2syc9zqzdtjuhwlyj8vs5favs3ydzt2f4k75ek85pjk6d9qp25p3yq3qm3x4unf7ydpl6hkp88jtfd3ysnqfkpcpre67e256afz79gtzw8adkrref7macsgs8qvna3d0nej7ggrdg5l2qxsl9kwjljpj5q0zkj2dv7z6qcwp0zs9d2kzjszy5njprnd363w8p2ynr3jmx06vgv59rn2fxtlgx8ppzhw763h2u6rhpu8qdjhuejpk6tdqhragd9xl3uagy28nwj75tqrvh89qvdg4uhhzf75dn706hlmz6efzpnyvw2pddcf08wz208fte2kx7g3xp6zp7s30mhyy00d6v8etzzt9888cz2hxgs"
RECIPIENTS = [ADMIN, MACHINE, YK1, YK2, YK3]
ANCHORS = ["admin", "machine", "yk1", "yk2", "yk3"]
DIGEST = hashlib.sha256(("\n".join(RECIPIENTS) + "\n").encode()).hexdigest()[:16]

CENTRAL_VAULT = Path("units") / "materia" / "state" / "secrets" / "vault.yml"
BOOT_BUNDLE = "boot-secrets"

# A rule is matched by sops against the ABSOLUTE path of the file it is editing,
# so an anchored `^units/materia/state/secrets/` can never match and `sops
# units/materia/state/secrets/vault.yml` dies with "no matching creation rules
# found". The rule below leaves the anchor off; `must` is matched by this module
# against repository-relative paths, so it keeps its anchor.
PROFILES = {
    "platform": {
        "rule": r"units/materia/state/secrets/vault\.yml$",
        "config": ".sops.yaml",
        "must": r"^units/materia/state/secrets/vault\.yml$",
    },
}
PROFILE_MARKER = re.compile(r"homelab-tooling sops-policy render --profile ([a-z]+)")

BEGIN = "<!-- BEGIN GENERATED: secrets table (homelab-tooling secrets-index table) -->"
END = "<!-- END GENERATED: secrets table -->"
RUN_REF = re.compile(r"/run/homelab/secrets/([A-Za-z0-9._-]+\.yaml)")
UNIT_REF = re.compile(r"^Secret=([A-Za-z0-9._-]+)(?:,|$)", re.MULTILINE)
# Backup runtime secrets are rendered by the Materia backups component from
# component-scoped Podman secrets; only the two boot outputs are projected from
# hosts.server into the boot bundle.
RUNTIME_SECRET_OUTPUTS = frozenset({"restic-password.yaml", "r2-credentials.yaml"})


def bundle_relative_path(bundle: str) -> Path:
    if bundle != BOOT_BUNDLE:
        raise ValueError(
            f"unknown secrets bundle {bundle!r}; boot outputs project into boot-secrets"
        )
    return CENTRAL_VAULT


def find_checkout_root() -> Path:
    """Locate the repository checkout from cwd, or from this module in a build."""
    for start in (Path.cwd().resolve(), Path(__file__).resolve()):
        for parent in (start, *start.parents):
            if (parent / ".sops.yaml").is_file() and (parent / "units" / "secrets").is_dir():
                return parent
    return Path.cwd().resolve()


def run_command(args: list[str]) -> str:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"{' '.join(args)} failed")
    return result.stdout


# --- SOPS policy -------------------------------------------------------------


def render(profile: str) -> str:
    rule = PROFILES[profile]["rule"]
    lines = [
        f"# Generated by homelab-tooling sops-policy {DIGEST}. Do not edit by hand.",
        "# Run `homelab-tooling sops-policy render --profile " + profile + "`.",
        "#",
        "# Every reader below can decrypt every file the rule matches. The admin",
        "# identity is first so a no-token decrypt prompts once; the machine",
        "# identity is the unattended host reader and is intentional.",
        "keys:",
    ]
    for anchor, recipient in zip(ANCHORS, RECIPIENTS, strict=True):
        lines.append(f"  - &{anchor} {recipient}")
    lines += ["creation_rules:", f"  - path_regex: {rule}", "    key_groups:", "      - age:"]
    for anchor in ANCHORS:
        lines.append(f"          - *{anchor}")
    return "\n".join(lines) + "\n"


def age_recipients(path: Path) -> list[str]:
    # A tracked symlink is not ciphertext: git stores the link, not the file it
    # names, and an image's /etc link points at /usr/share, which exists only
    # after a merge. Reading through it would fail the whole scan.
    if path.is_symlink() or not path.is_file():
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    found = re.findall(r'"recipient"\s*:\s*"(age1[^"]+)"', text)
    if found:
        return found
    return re.findall(r"^\s*-?\s*recipient:\s*(age1\S+)\s*$", text, re.MULTILINE)


def config_parts(path: Path) -> tuple[list[str], list[str]]:
    text = path.read_text(encoding="utf-8")
    before, _, _ = text.partition("creation_rules:")
    keys = re.findall(r"age1[a-z0-9]+", before)
    rules = []
    for match in re.finditer(r"^\s*-?\s*path_regex:\s*(.+?)\s*$", text, re.MULTILINE):
        rule = match.group(1).strip()
        if len(rule) >= 2 and rule[0] == rule[-1] and rule[0] in "\"'":
            rule = rule[1:-1]
        rules.append(rule)
    return keys, rules


def profile_of(config: Path) -> str | None:
    """The single canonical profile the renderer stamped into the config."""
    marker = PROFILE_MARKER.search(config.read_text(encoding="utf-8"))
    if marker is None:
        return None
    name = marker.group(1)
    return name if name in PROFILES else None


def tracked(repo: Path) -> list[str]:
    return run_command(["git", "-C", str(repo), "ls-files"]).splitlines()


def policy_check(
    repo: Path,
    config: Path | None = None,
    out: TextIO | None = None,
    errors: TextIO | None = None,
) -> int:
    out = sys.stdout if out is None else out
    errors = sys.stderr if errors is None else errors

    def err(message: str) -> None:
        print(f"sops-policy: {message}", file=errors)

    if config is None:
        found = [
            (profile, repo / spec["config"])
            for profile, spec in PROFILES.items()
            if (repo / spec["config"]).exists()
        ]
        if not found:
            err(f"no SOPS config under {repo}")
            return 1
        config = found[0][1]

    if not config.exists():
        err(f"{config} is missing")
        return 1

    text = config.read_text(encoding="utf-8")
    if f"homelab-tooling sops-policy {DIGEST}" not in text:
        err(f"{config} is not rendered from canonical policy {DIGEST}")
        return 1

    keys, rules = config_parts(config)
    if keys != RECIPIENTS:
        err(f"{config} recipients are {keys}, want {RECIPIENTS}")
        return 1
    if not rules:
        err(f"{config} has no creation rule")
        return 1
    profile = profile_of(config)
    if profile is None:
        err(f"{config} matches no known policy profile")
        return 1
    if rules != [PROFILES[profile]["rule"]]:
        err(f"{config} creation rules are {rules}, want [{PROFILES[profile]['rule']}]")
        return 1

    problems = 0
    files = tracked(repo)
    encrypted: dict[str, list[str]] = {}
    for rel in files:
        recipients = age_recipients(repo / rel)
        if recipients:
            encrypted[rel] = recipients

    central = CENTRAL_VAULT.as_posix()
    for rel in sorted(set(encrypted) - {central}):
        err(f"{rel} is an extra tracked ciphertext; only {central} is allowed")
        problems += 1

    for rel, recipients in encrypted.items():
        if not any(re.search(rule, rel) for rule in rules):
            err(f"{rel} is encrypted but matched by no creation rule")
            problems += 1
            continue
        if recipients != RECIPIENTS:
            err(f"{rel} recipients are {recipients}, want {RECIPIENTS}")
            problems += 1

    must = PROFILES[profile]["must"]
    required = [rel for rel in files if must and re.search(must, rel)]
    if must and not required:
        err(f"{must} is missing from the tracked tree; the central vault must be encrypted")
        problems += 1
    for rel in required:
        if rel in encrypted:
            continue
        err(f"{rel} must be encrypted but has no SOPS metadata")
        problems += 1

    if problems:
        return 1
    print(
        f"ok   {profile or 'repo'}: {len(encrypted)} ciphertext file(s), "
        f"{len(rules)} rule(s), canonical {DIGEST}",
        file=out,
    )
    return 0


def rekey_policy(repo: Path, config: Path, rotate: bool, out: TextIO | None = None) -> int:
    out = sys.stdout if out is None else out
    count = 0
    for rel in tracked(repo):
        path = repo / rel
        if not age_recipients(path):
            continue
        args = ["sops", "--config", str(config), "updatekeys", "-y", str(path)]
        run_command(args)
        if rotate:
            run_command(["sops", "--config", str(config), "rotate", "--in-place", str(path)])
        count += 1
    print(f"ok   rekeyed {count} ciphertext file(s)", file=out)
    return 0


def _policy_error(message: str, errors: TextIO | None = None) -> None:
    print(f"sops-policy: {message}", file=sys.stderr if errors is None else errors)


def sops_policy_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="homelab-tooling sops-policy", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render")
    p_render.add_argument("--profile", choices=sorted(PROFILES), required=True)
    p_render.add_argument("--out")

    p_check = sub.add_parser("check")
    p_check.add_argument("--repo", default=".")
    p_check.add_argument("--config")

    p_rekey = sub.add_parser("rekey")
    p_rekey.add_argument("--repo", default=".")
    p_rekey.add_argument("--config")
    p_rekey.add_argument("--rotate", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "render":
        content = render(args.profile)
        if args.out:
            Path(args.out).write_text(content, encoding="utf-8")
        else:
            sys.stdout.write(content)
        return 0

    repo = Path(args.repo).resolve()
    # A subdirectory inside a work tree is still a valid policy root for the
    # paths and git index relative to it; only a path outside a work tree is
    # refused.
    inside = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
    )
    if inside.returncode != 0 or inside.stdout.strip() != "true":
        _policy_error(f"{repo} is not a git checkout")
        return 2

    if args.command == "check":
        return policy_check(repo, Path(args.config).resolve() if args.config else None)

    config = Path(args.config).resolve() if args.config else repo / ".sops.yaml"
    try:
        return rekey_policy(repo, config, args.rotate)
    except RuntimeError as exc:
        _policy_error(str(exc))
        return 1


# --- boot-output index -------------------------------------------------------


def output_shape(output: dict) -> str:
    shape = output.get("output") or output.get("format", "document")
    return "document" if shape == "yaml" else shape


def load_index(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def render_manifest(index: dict) -> str:
    lines = []
    for output in index.get("outputs", []):
        lines.append(
            " ".join(
                [
                    output["name"],
                    output["bundle"],
                    output["key"],
                    output["uid"],
                    output["gid"],
                    output["mode"],
                    output_shape(output),
                ]
            )
        )
    return "\n".join(lines) + "\n"


def index_list_lines(index: dict) -> list[str]:
    return [
        f"{output['name']}\t{output['bundle']}\t{output.get('consumer', '')}"
        for output in index.get("outputs", [])
    ]


def index_bundle(index: dict, name: str) -> str | None:
    for output in index.get("outputs", []):
        if name in {output["name"], output["bundle"]}:
            return output["bundle"]
    return None


def index_bundles(index: dict) -> list[str]:
    return sorted({output["bundle"] for output in index.get("outputs", [])})


def index_consumers(index: dict, bundle: str) -> list[str]:
    lines = []
    for output in index.get("outputs", []):
        consumer = output.get("consumer", "")
        if output.get("bundle") == bundle and consumer:
            lines.append(f"  {output['name']}: {consumer}")
    return lines


def render_table(index: dict) -> str:
    lines = [
        "| Secret | Where it lives | Installed as | Read by |",
        "| --- | --- | --- | --- |",
    ]
    for output in index.get("outputs", []):
        consumer = output.get("consumer", "")
        if output.get("staged"):
            reader = "staged: no consumer yet"
        else:
            reader = f"`{consumer}`" if consumer else "none"
        lines.append(
            f"| `{output['name']}` | `{bundle_relative_path(output['bundle']).as_posix()}` key "
            f"`{output['key']}`, {output_shape(output)}; projected into `{output['bundle']}` "
            f"| `{output['uid']}:{output['gid']}` `{output['mode']}` | {reader} |"
        )
    return "\n".join(lines) + "\n"


def committed_table(path: Path) -> str | None:
    """The table between the markers, or None when the document has no region."""
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        start = lines.index(BEGIN) + 1
        end = lines.index(END)
    except ValueError:
        return None
    return "\n".join(lines[start:end]) + "\n"


def secrets_index_command(argv: list[str]) -> int:
    root = find_checkout_root()
    default_index = root / "units" / "secrets" / "state" / "index.json"
    default_doc = root / "docs" / "secrets.md"
    parser = argparse.ArgumentParser(prog="homelab-tooling secrets-index", description=__doc__)
    parser.add_argument(
        "command", choices=["render-manifest", "bundles", "bundle", "list", "table"]
    )
    parser.add_argument("name", nargs="?")
    parser.add_argument("--index", default=str(default_index))
    parser.add_argument("--out")
    parser.add_argument(
        "--check",
        action="store_true",
        help="with table: fail when docs/secrets.md differs from the index",
    )
    args = parser.parse_args(argv)

    index = load_index(Path(args.index))
    outputs = index.get("outputs", [])
    if args.command == "table":
        table = render_table(index)
        if not args.check:
            sys.stdout.write(table)
            return 0
        committed = committed_table(default_doc)
        if committed is None:
            print(f"secrets-index: {default_doc} has no generated table region", file=sys.stderr)
            return 1
        # Blank lines around the table are the document's business; the rows are not.
        if committed.strip() != table.strip():
            print(
                f"secrets-index: {default_doc.relative_to(root)} is stale; regenerate it with "
                "homelab-tooling secrets-index table",
                file=sys.stderr,
            )
            for line in difflib.unified_diff(
                committed.splitlines(), table.splitlines(), "committed", "rendered", lineterm=""
            ):
                print(line, file=sys.stderr)
            return 1
        print(f"ok   {len(outputs)} output(s) render the document's table")
        return 0
    if args.command == "list":
        for line in index_list_lines(index):
            print(line)
        return 0
    if args.command == "bundle":
        if not args.name:
            parser.error("bundle needs an output or bundle name")
        resolved = index_bundle(index, args.name)
        if resolved is None:
            print(f"secrets-index: {args.name} is not an output or bundle", file=sys.stderr)
            return 1
        print(resolved)
        return 0
    if args.command == "bundles":
        for bundle in index_bundles(index):
            print(bundle)
        return 0

    content = render_manifest(index)
    if args.out:
        Path(args.out).write_text(content, encoding="utf-8")
    else:
        sys.stdout.write(content)
    return 0


# --- secrets check -----------------------------------------------------------


def yaml_key_paths(text: str) -> set[tuple[str, ...]]:
    """Every mapping key path in a SOPS YAML document, excluding the sops block."""
    paths: set[tuple[str, ...]] = set()
    frames: list[tuple[int, str]] = []
    skipping_sops = False
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent == 0:
            key, _, _ = stripped.partition(":")
            key = key.strip().strip("'\"")
            frames = [] if key == "sops" else [(0, key)]
            skipping_sops = key == "sops"
            if not skipping_sops:
                paths.add((key,))
            continue
        if skipping_sops:
            continue
        while frames and indent <= frames[-1][0]:
            frames.pop()
        key, _, rest = stripped.partition(":")
        key = key.strip().strip("'\"")
        path = (*(name for _, name in frames), key)
        paths.add(path)
        if not rest.strip():
            frames.append((indent, key))
    return paths


def manifest_rows(manifest: Path) -> list[tuple[str, str, str, str, str, str, str]]:
    rows = []
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 7:
            rows.append((parts[0], parts[1], parts[2], parts[3], parts[4], parts[5], parts[6]))
        elif len(parts) >= 4:
            fmt = parts[4] if len(parts) > 4 else "document"
            rows.append((parts[0], parts[0], "*", parts[1], parts[2], parts[3], fmt))
    return rows


def check_secrets(
    repo: Path,
    shadow: bool = False,
    out: TextIO | None = None,
    errors: TextIO | None = None,
) -> int:
    out = sys.stdout if out is None else out
    errors = sys.stderr if errors is None else errors
    index_path = repo / "units" / "secrets" / "state" / "index.json"
    manifest_path = (
        repo
        / "units"
        / "hosts"
        / "server"
        / "state"
        / "rootfs"
        / "usr"
        / "share"
        / "homelab"
        / "secrets.manifest"
    )
    if not index_path.exists():
        print(f"secrets-check: {index_path} is missing", file=errors)
        return 1
    index = json.loads(index_path.read_text(encoding="utf-8"))
    outputs = index.get("outputs", [])
    bundles = index.get("bundles", {})
    problems = 0

    def bad(message: str) -> None:
        nonlocal problems
        print(f"secrets-check: {message}", file=errors)
        problems += 1

    if "operator" in index:
        bad("index has a retired operator file list")

    central_path = repo / CENTRAL_VAULT
    vault_text = (
        central_path.read_text(encoding="utf-8", errors="replace") if central_path.is_file() else ""
    )
    vault_paths = yaml_key_paths(vault_text)
    if central_path.is_file() and (
        re.search(r"^sops:\s*$", vault_text, re.MULTILINE) is None
        or not age_recipients(central_path)
    ):
        bad(f"{CENTRAL_VAULT.as_posix()} has no SOPS metadata")

    names: set[str] = set()
    for output in outputs:
        name = output.get("name", "")
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.yaml", name):
            bad(f"bad output name {name!r}")
            continue
        if name in names:
            bad(f"duplicate output {name}")
        names.add(name)
        bundle_token = output.get("bundle", "")
        if bundles.get(name) != bundle_token:
            bad(f"{name}: bundles[{name}] does not match output.bundle")
        if bundle_token != BOOT_BUNDLE:
            bad(f"{name}: bundle must be {BOOT_BUNDLE}, got {bundle_token!r}")
        uid = output.get("uid", "")
        gid = output.get("gid", "")
        if uid != "root" or gid != "root":
            bad(f"{name}: owner must be root:root, got {uid}:{gid}")
        mode = output.get("mode", "")
        if not re.fullmatch(r"0?[46]00", mode):
            bad(f"{name}: mode must be 0400 or 0600, got {mode!r}")
        fmt = output_shape(output)
        if fmt not in {"value", "document", "env"}:
            bad(f"{name}: unknown output {fmt!r}")
        if bundle_token != BOOT_BUNDLE:
            continue
        if not central_path.is_file():
            bad(f"{name}: central vault is missing at {CENTRAL_VAULT.as_posix()}")
            continue
        key = output.get("key", "")
        if key == "*":
            bad(f"{name}: wildcard key is not allowed; boot outputs name a hosts.server path")
        elif not key:
            bad(f"{name}: {fmt} output has no key")
        elif key != "hosts.server" and not key.startswith("hosts.server."):
            bad(f"{name}: output key {key!r} must be under hosts.server")
        elif tuple(key.split(".")) not in vault_paths:
            bad(f"{name}: {fmt} output key {key!r} does not resolve in {CENTRAL_VAULT.as_posix()}")

        # The shadow comparison renders the manifest only; the full check below
        # also proves every consumer path still exists and names its output.
        if shadow:
            continue
        consumer = output.get("consumer", "")
        if output.get("staged"):
            continue
        if not consumer:
            bad(f"{name}: has no consumer")
            continue
        consumer_path = repo / consumer
        if not consumer_path.exists():
            bad(f"{name}: consumer {consumer} does not exist")
        elif not output.get("indirect"):
            text = consumer_path.read_text(encoding="utf-8", errors="replace")
            if name not in text and name.removesuffix(".yaml") not in text:
                bad(f"{name}: {consumer} does not name it")

    for name in sorted(set(bundles) - names):
        bad(f"bundles has {name} with no output")
    for name, bundle_token in sorted(bundles.items()):
        if bundle_token != BOOT_BUNDLE:
            bad(f"bundles[{name}] must be {BOOT_BUNDLE}, got {bundle_token!r}")

    expected = sorted(
        (o["name"], o["bundle"], o["key"], o["uid"], o["gid"], o["mode"], output_shape(o))
        for o in outputs
    )
    actual = sorted(manifest_rows(manifest_path))
    if shadow:
        if expected != actual:
            print(
                "secrets-check: rendered manifest differs from the committed manifest",
                file=errors,
            )
            for row in sorted(set(expected) - set(actual)):
                print(f"  missing from manifest: {row}", file=errors)
            for row in sorted(set(actual) - set(expected)):
                print(f"  only in manifest: {row}", file=errors)
            return 1
        if problems:
            print(f"secrets-check: {problems} problem(s)", file=errors)
            return 1
        print(f"ok   {len(outputs)} output(s) render the committed manifest", file=out)
        return 0
    if expected != actual:
        bad("manifest and index disagree; run homelab-tooling secrets-check --shadow for the diff")

    for rel in tracked(repo):
        if not (
            rel.startswith(
                (
                    "units/hosts/server/state/",
                    "units/boot-helper/src/",
                    "units/tooling/src/",
                    "units/platform/state/",
                    "units/materia/state/",
                )
            )
            and rel.endswith((".sh", ".py", ".container", ".service", ".timer"))
        ):
            continue
        text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        for ref in RUN_REF.findall(text):
            if ref not in names and ref not in RUNTIME_SECRET_OUTPUTS:
                bad(f"{rel}: /run reference {ref} has no index output")
        for ref in UNIT_REF.findall(text):
            # Native Materia components use their own vault namespace.
            if ref.startswith("materia-"):
                continue
            if f"{ref}.yaml" not in names:
                bad(f"{rel}: Podman secret {ref} has no index output")

    if problems:
        print(f"secrets-check: {problems} problem(s)", file=errors)
        return 1
    print(
        f"ok   {len(outputs)} output(s), {len(set(bundles.values()))} bundle(s)",
        file=out,
    )
    return 0


def secrets_check_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="homelab-tooling secrets-check", description=__doc__)
    parser.add_argument(
        "--shadow", action="store_true", help="compare the rendered manifest and exit"
    )
    parser.add_argument("--repo", default=None)
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve() if args.repo else find_checkout_root()
    return check_secrets(repo, args.shadow)


# --- drift guard -------------------------------------------------------------


def check_drift(repo: Path, out: TextIO | None = None, errors: TextIO | None = None) -> int:
    out = sys.stdout if out is None else out
    errors = sys.stderr if errors is None else errors
    checks = 0
    problems = 0

    def ok(what: str) -> None:
        nonlocal checks
        checks += 1
        print(f"ok   {what}", file=out)

    def fail(what: str, why: str = "") -> None:
        nonlocal checks, problems
        checks += 1
        problems += 1
        if why:
            print(f"FAIL {what}: {why}", file=errors)
        else:
            print(f"FAIL {what}", file=errors)

    config = repo / ".sops.yaml"
    if not config.is_file():
        fail(
            "the committed config is the canonical render",
            ".sops.yaml is missing; the central vault ciphertext is keyed by it",
        )
    else:
        try:
            rendered = render("platform")
        except Exception as exc:
            fail("the canonical policy renders profile platform", str(exc))
        else:
            current = config.read_text(encoding="utf-8")
            if current == rendered:
                ok("the committed config is the canonical render")
            else:
                fail(
                    "the committed config is the canonical render",
                    ".sops.yaml differs from the canonical sops-policy render; "
                    "render it rather than editing a recipient",
                )
                diff = list(
                    difflib.unified_diff(
                        current.splitlines(),
                        rendered.splitlines(),
                        fromfile=str(config),
                        tofile="rendered",
                        lineterm="",
                    )
                )
                for line in diff[2:14]:
                    print("     " + line, file=out)

    capture = io.StringIO()
    try:
        result = policy_check(repo, None, out=capture, errors=capture)
    except Exception as exc:
        result = 1
        capture.write(str(exc))
    output = capture.getvalue().rstrip("\n")
    if result == 0:
        ok(f"the policy check accepts the ciphertext and config ({output})")
    else:
        fail("the policy check accepts the ciphertext and config", output)

    print(file=out)
    print(f"{checks} checks, {problems} problems", file=out)
    return 0 if problems == 0 else 1


def check_sops_drift_command(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="homelab-tooling check-sops-drift", description=__doc__)
    parser.add_argument("--repo", default=None)
    args = parser.parse_args(argv)
    repo = Path(args.repo).resolve() if args.repo else find_checkout_root()
    return check_drift(repo)


COMMANDS = {
    "sops-policy": sops_policy_command,
    "secrets-check": secrets_check_command,
    "secrets-index": secrets_index_command,
    "check-sops-drift": check_sops_drift_command,
}


if __name__ == "__main__":
    raise SystemExit(secrets_index_command(sys.argv[1:]))
