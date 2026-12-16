import pathlib

OUT = pathlib.Path(r"C:\Users\andrp\Documents\Programming\UNB\PPGI\TP2\modelos_uppaal")
OUT.mkdir(parents=True, exist_ok=True)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class T:
    def __init__(self, name, param=None, decl=""):
        self.name, self.param, self.decl = name, param, decl
        self.locs, self.trs, self.init = [], [], None

    def loc(self, name, x, y, inv=None, kind=None, nx=None, ny=None, ix=None, iy=None):
        lid = f"{self.name}_{name}"
        self.locs.append((lid, name, x, y, inv, kind,
                          x + (-24 if nx is None else nx),
                          y + (-34 if ny is None else ny),
                          x + (-24 if ix is None else ix),
                          y + (18 if iy is None else iy)))
        if self.init is None:
            self.init = lid
        return lid

    def tr(self, s, d, select=None, guard=None, sync=None, assign=None,
           nails=None, lx=None, ly=None, dy=18):
        self.trs.append((f"{self.name}_{s}", f"{self.name}_{d}",
                         select, guard, sync, assign, nails or [], lx, ly, dy))

    def xml(self):
        o = ["\t<template>", f"\t\t<name>{self.name}</name>"]
        if self.param:
            o.append(f"\t\t<parameter>{esc(self.param)}</parameter>")
        o.append(f"\t\t<declaration>{esc(self.decl)}</declaration>")
        loc_xy = {}
        for lid, name, x, y, inv, kind, nx, ny, ix, iy in self.locs:
            loc_xy[lid] = (x, y)
            o.append(f'\t\t<location id="{lid}" x="{x}" y="{y}"><name x="{nx}" y="{ny}">{name}</name>')
            if inv:
                o.append(f'\t\t\t<label kind="invariant" x="{ix}" y="{iy}">{esc(inv)}</label>')
            if kind == "u":
                o.append("\t\t\t<urgent/>")
            if kind == "c":
                o.append("\t\t\t<committed/>")
            o.append("\t\t</location>")
        o.append(f'\t\t<init ref="{self.init}"/>')
        for s, d, sel, g, sy, a, nails, lx, ly, dy in self.trs:
            o.append(f'\t\t<transition><source ref="{s}"/><target ref="{d}"/>')
            labels = [(k, v) for k, v in (("select", sel), ("guard", g), ("synchronisation", sy), ("assignment", a)) if v]
            if lx is None or ly is None:
                if nails:
                    mx = sum(p[0] for p in nails) // len(nails)
                    my = sum(p[1] for p in nails) // len(nails)
                else:
                    sx, sy_ = loc_xy[s]
                    dx, dy_ = loc_xy[d]
                    mx, my = (sx + dx) // 2, (sy_ + dy_) // 2
                bx = mx - 60 if lx is None else lx
                by = my - (len(labels) * dy) // 2 if ly is None else ly
            else:
                bx, by = lx, ly
            for idx, (kind, val) in enumerate(labels):
                o.append(f'\t\t\t<label kind="{kind}" x="{bx}" y="{by + idx * dy}">{esc(val)}</label>')
            for nx, ny in nails:
                o.append(f'\t\t\t<nail x="{nx}" y="{ny}"/>')
            o.append("\t\t</transition>")
        o.append("\t</template>")
        return "\n".join(o)


def declaration(sorting, nboxes=2):
    return f"""// =============================================================================
// Lab Samples Logistics (RoboMAX) - Verificacao Formal com Catalogo PSP-UPPAAL
// Escala temporal: 1 u.t. = 1 minuto (calibrada conforme diretriz CLSI GP44-A4)
// 5 automatos do sistema + 4 observadores PSP (REQ-01a, REQ-03, REQ-04, REQ-05)
// =============================================================================
const int NBOXES = {nboxes};
const int CATALOG_SIZE = 10;
const int MAX_BATCH = 4;

// true = controlador nominal (ordenacao EDF por menor lifespan residual)
// false = contraexemplo (estado sorting_by_lifetime visitado sem reordenar)
const bool ENABLE_SORTING = {"true" if sorting else "false"};

// REQ-01a: limite maximo de turnaround da caixa para janela STAT (30 min, CLSI)
const int T_LIFESPAN = 30;

typedef int[1, NBOXES] box_id_t;
typedef int[0, NBOXES] box_slot_t;
typedef int[1, MAX_BATCH] batch_size_t;
typedef int[0, CATALOG_SIZE - 1] catalog_idx_t;
typedef int[0, CATALOG_SIZE] sample_ref_t;

// Catalogo CLSI GP44-A4 (1 u.t. = 1 min):
// 101..106: Exames bioquimicos de rotina (60, 90 e 120 min - limite classico de 2h CLSI GP44-A4)
// 107..110: Exames urgentes/STAT termolabeis (22 a 28 min, janela critica de 15-30 min)
// Nota: seed=6, qty=4 sorteia [107,108,109,110] -> [28,26,24,22] (lote 100% STAT em ordem reversa)
const int CATALOG_BARCODE[CATALOG_SIZE] = {{101, 102, 103, 104, 105, 106, 107, 108, 109, 110}};
const int CATALOG_TTL[CATALOG_SIZE]     = {{ 60,  60,  90,  90, 120, 120,  28,  26,  24,  22}};

// Canais do sistema
chan req_delivery[box_id_t];
chan dispatch[box_id_t];
chan arrive_lab[box_id_t];
chan pick_up_box;
chan open_box[box_id_t];
chan load_sample[box_id_t];
urgent broadcast chan finish_box[box_id_t];
chan release_station;
broadcast chan human_take;
broadcast chan human_done;

// Canais de observacao (instrumentacao PSP-UPPAAL indexada por caixa/etapa)
broadcast chan obs_locked[box_id_t];
broadcast chan obs_open[box_id_t];
broadcast chan obs_empty[box_id_t];
broadcast chan obs_transit[box_id_t];
broadcast chan obs_atlab[box_id_t];
broadcast chan obs_bas[box_id_t];
broadcast chan obs_busy[box_id_t];
broadcast chan obs_rc[6]; // 0 pick_up,1 unlocking,2 scanning,3 sorting,4 loading,5 complete

clock op_clk;
clock elapsed_time[box_id_t]; // tempo continuo desde o lacre/despacho (SampleBox.locked)

bool human_present = false;
bool can_toggle_presence = true;
box_slot_t active_box = 0;
bool box_in_pipeline[box_id_t];
bool ready_to_dispatch[box_id_t];

int[0, MAX_BATCH] box_rem_qty[box_id_t];
sample_ref_t box_samples[box_id_t][MAX_BATCH];

// Rastreamento causal nao-intrusivo de precedencia para verificacao de ordem FIFO
bool waiting_at_lab[box_id_t];
bool older_arrival[box_id_t][box_id_t];

void draw_box_samples(box_id_t id, batch_size_t qty, catalog_idx_t seed) {{
    int k;
    box_rem_qty[id] = qty;
    for (k = 0; k < MAX_BATCH; k++) {{
        if (k < qty) box_samples[id][k] = ((seed + k) % CATALOG_SIZE) + 1;
        else box_samples[id][k] = 0;
    }}
}}

void clear_box_samples(box_id_t id) {{
    int k;
    box_rem_qty[id] = 0;
    for (k = 0; k < MAX_BATCH; k++) box_samples[id][k] = 0;
}}

int next_sample_ttl(box_id_t id) {{
    if (box_rem_qty[id] == 0 || box_samples[id][0] == 0) return 0;
    return CATALOG_TTL[box_samples[id][0] - 1];
}}

void sort_active_box() {{
    int i; int j; int n; sample_ref_t key; int kt;
    if (!ENABLE_SORTING || active_box == 0) return;
    n = box_rem_qty[active_box];
    for (i = 1; i < n; i++) {{
        key = box_samples[active_box][i];
        kt = CATALOG_TTL[key - 1];
        j = i - 1;
        while (j >= 0 && CATALOG_TTL[box_samples[active_box][j] - 1] > kt) {{
            box_samples[active_box][j + 1] = box_samples[active_box][j];
            j--;
        }}
        box_samples[active_box][j + 1] = key;
    }}
}}

void pop_sample(box_id_t id) {{
    int k;
    if (box_rem_qty[id] > 0) {{
        box_rem_qty[id]--;
        for (k = 0; k < box_rem_qty[id]; k++) box_samples[id][k] = box_samples[id][k + 1];
        box_samples[id][box_rem_qty[id]] = 0;
    }}
}}
"""


def build():
    ts = []
    # ---------------- SampleBox ----------------
    # Monitorable states: empty, locked, open, expired
    sb = T("SampleBox", "const box_id_t id", "")
    sb.loc("empty", 0, 0, nx=-24, ny=-34)
    sb.loc("LOCKED_ENTER", 420, 0, kind="c", nx=-48, ny=-34)
    sb.loc("DISPATCH", 700, 0, kind="c", nx=-34, ny=-34)
    sb.loc("locked", 980, 0, nx=-24, ny=-34)
    sb.loc("OPEN_ENTER", 980, 240, kind="c", nx=18, ny=-8)
    sb.loc("open", 460, 480, nx=-18, ny=-34)
    sb.loc("expired", 980, 480, nx=-26, ny=-34)
    sb.loc("EMPTY_ENTER", 0, 240, kind="c", nx=-115, ny=-8)
    sb.tr("empty", "LOCKED_ENTER",
          select="qty : batch_size_t, seed : catalog_idx_t",
          guard="ready_to_dispatch[id]",
          assign="ready_to_dispatch[id] = false, elapsed_time[id] = 0, draw_box_samples(id, qty, seed)",
          lx=20, ly=-95)
    sb.tr("LOCKED_ENTER", "DISPATCH", sync="obs_locked[id]!", lx=500, ly=14)
    sb.tr("DISPATCH", "locked", sync="dispatch[id]!", lx=790, ly=14)
    sb.tr("locked", "OPEN_ENTER", sync="open_box[id]?",
          nails=[(920, 120)], lx=805, ly=110)
    sb.tr("locked", "OPEN_ENTER", guard="active_box == id", sync="human_take?",
          nails=[(1040, 120)], lx=1052, ly=102)
    sb.tr("OPEN_ENTER", "open", sync="obs_open[id]!", lx=730, ly=350)
    sb.tr("open", "open", guard="elapsed_time[id] <= next_sample_ttl(id)", sync="load_sample[id]?",
          assign="pop_sample(id)",
          nails=[(380, 600), (540, 600)], lx=285, ly=610)
    sb.tr("open", "expired", guard="elapsed_time[id] > next_sample_ttl(id)", sync="load_sample[id]?",
          assign="pop_sample(id)", lx=585, ly=492)
    sb.tr("expired", "expired", sync="load_sample[id]?", assign="pop_sample(id)",
          nails=[(1070, 560), (940, 580)], lx=1080, ly=540)
    sb.tr("open", "EMPTY_ENTER", sync="finish_box[id]?", assign="clear_box_samples(id), elapsed_time[id] = 0",
          nails=[(180, 390)], lx=10, ly=410)
    sb.tr("expired", "EMPTY_ENTER", sync="finish_box[id]?", assign="clear_box_samples(id), elapsed_time[id] = 0",
          nails=[(640, 260)], lx=420, ly=235)
    sb.tr("open", "EMPTY_ENTER", guard="active_box == id", sync="human_done?", assign="clear_box_samples(id), elapsed_time[id] = 0",
          nails=[(340, 280)], lx=150, ly=285)
    sb.tr("EMPTY_ENTER", "empty", sync="obs_empty[id]!", lx=16, ly=110)
    ts.append(sb)

    # ---------------- Transport ----------------
    # Monitorable states: idle, fetching_samples, in_transit, at_lab
    tp = T("Transport", "const box_id_t id", "")
    tp.loc("idle", 0, 0, nx=-18, ny=-34)
    tp.loc("fetching_samples", 280, 0, kind="u", nx=-58, ny=-34)
    tp.loc("TRANSIT_ENTER", 540, 0, kind="c", nx=-52, ny=-34)
    tp.loc("in_transit", 800, 0, inv="elapsed_time[id] <= 5", nx=-36, ny=-34, ix=-68, iy=18)
    tp.loc("ATLAB_ENTER", 1080, 0, kind="c", nx=-44, ny=-34)
    tp.loc("at_lab", 1080, 220, nx=18, ny=-8)
    tp.tr("idle", "fetching_samples", sync="req_delivery[id]?", assign="ready_to_dispatch[id] = true",
          lx=38, ly=-48)
    tp.tr("fetching_samples", "TRANSIT_ENTER", sync="dispatch[id]?", lx=355, ly=-28)
    tp.tr("TRANSIT_ENTER", "in_transit", sync="obs_transit[id]!", lx=610, ly=-28)
    tp.tr("in_transit", "ATLAB_ENTER", guard="elapsed_time[id] >= 3", sync="arrive_lab[id]!",
          lx=865, ly=-48)
    tp.tr("ATLAB_ENTER", "at_lab", sync="obs_atlab[id]!", lx=1096, ly=100)
    tp.tr("at_lab", "idle", sync="finish_box[id]?",
          nails=[(940, 220), (140, 220)], lx=470, ly=195)
    tp.tr("at_lab", "idle", guard="active_box == id", sync="human_done?",
          nails=[(940, 300), (140, 300)], lx=460, ly=308)
    ts.append(tp)

    # ---------------- TrackSystem ----------------
    # Monitorable states: idle, collecting_samples, requesting_delivery, box_at_station, station_busy
    # Decoupled arrivals: ward requests allowed even during station_busy (bounded only by NBOXES)
    tsd = """box_slot_t fila[NBOXES];
int[0, NBOXES] q_size = 0;
box_id_t collecting_id = 1;

void enqueue(box_id_t id) {
    int j;
    for (j = 1; j <= NBOXES; j++) {
        if (waiting_at_lab[j]) older_arrival[j][id] = true;
    }
    waiting_at_lab[id] = true;
    fila[q_size] = id;
    q_size++;
    active_box = fila[0];
    can_toggle_presence = true;
}

void mark_served(box_id_t id) {
    int k;
    waiting_at_lab[id] = false;
    for (k = 1; k <= NBOXES; k++) older_arrival[id][k] = false;
}

void dequeue() {
    int i;
    box_in_pipeline[fila[0]] = false;
    q_size--;
    for (i = 0; i < q_size; i++) fila[i] = fila[i + 1];
    fila[q_size] = 0;
    active_box = fila[0];
    can_toggle_presence = true;
}"""
    tk = T("TrackSystem", None, tsd)
    tk.loc("idle", 0, 0, nx=-38, ny=-10)
    tk.loc("collecting_samples", 260, -240, kind="u", nx=-68, ny=-34)
    tk.loc("requesting_delivery", 760, -240, nx=-68, ny=-34)
    tk.loc("BAS_ENTER", 360, 0, kind="c", nx=-36, ny=-34)
    tk.loc("box_at_station", 760, 0, kind="u", nx=-52, ny=-34)
    tk.loc("BUSY_ROBOT", 560, 210, kind="c", nx=-105, ny=-8)
    tk.loc("BUSY_HUMAN", 960, 210, kind="c", nx=18, ny=-8)
    tk.loc("station_busy", 760, 420, nx=-46, ny=-34)
    tk.tr("idle", "collecting_samples", select="i : box_id_t", guard="!box_in_pipeline[i]",
          assign="collecting_id = i, box_in_pipeline[i] = true",
          lx=-130, ly=-180)
    tk.tr("idle", "BAS_ENTER", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)",
          lx=90, ly=-58)
    tk.tr("collecting_samples", "requesting_delivery", sync="req_delivery[collecting_id]!", assign="collecting_id = 1",
          nails=[(510, -270)], lx=410, ly=-315)
    tk.tr("requesting_delivery", "collecting_samples", select="i : box_id_t", guard="!box_in_pipeline[i]",
          assign="collecting_id = i, box_in_pipeline[i] = true",
          nails=[(510, -190)], lx=370, ly=-175)
    tk.tr("requesting_delivery", "BAS_ENTER", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)",
          lx=430, ly=-115)
    tk.tr("BAS_ENTER", "box_at_station", sync="obs_bas[active_box]!", lx=495, ly=-28)
    tk.tr("box_at_station", "box_at_station", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)",
          nails=[(940, -60), (940, 50)], lx=955, ly=-35)
    tk.tr("box_at_station", "BUSY_ROBOT", sync="obs_busy[active_box]!", lx=530, ly=85)
    tk.tr("box_at_station", "BUSY_HUMAN", guard="human_present", sync="obs_busy[active_box]!", lx=880, ly=85)
    tk.tr("BUSY_ROBOT", "station_busy", sync="pick_up_box!", assign="mark_served(active_box)",
          lx=465, ly=305)
    tk.tr("BUSY_HUMAN", "station_busy", sync="human_take!", assign="mark_served(active_box)",
          lx=890, ly=305)
    # Independent clinical-floor requests while station is busy (decoupled arrival stream)
    tk.tr("station_busy", "station_busy", select="i : box_id_t", guard="!box_in_pipeline[i]",
          sync="req_delivery[i]!", assign="box_in_pipeline[i] = true",
          nails=[(980, 380), (980, 460)], lx=995, ly=385)
    tk.tr("station_busy", "station_busy", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)",
          nails=[(680, 560), (840, 560)], lx=705, ly=568)
    tk.tr("station_busy", "idle", guard="q_size == 1", sync="release_station?", assign="dequeue()",
          nails=[(0, 420)], lx=190, ly=370)
    tk.tr("station_busy", "idle", guard="q_size == 1", sync="human_done?", assign="dequeue()",
          nails=[(640, 500), (-70, 500), (-70, 0)], lx=190, ly=508)
    tk.tr("station_busy", "BAS_ENTER", guard="q_size > 1", sync="release_station?", assign="dequeue()",
          nails=[(360, 290)], lx=230, ly=215)
    tk.tr("station_busy", "BAS_ENTER", guard="q_size > 1", sync="human_done?", assign="dequeue()",
          nails=[(200, 290)], lx=55, ly=145)
    ts.append(tk)

    # ---------------- RobotController ----------------
    rc = T("RobotController", None, "")
    rc.loc("idle", 0, 0, nx=-18, ny=-34)
    rc.loc("PICKUP_ENTER", 240, 0, kind="c", nx=-48, ny=-34)
    rc.loc("pick_up", 480, 0, kind="u", nx=-28, ny=-34)
    rc.loc("UNLOCK_ENTER", 740, 0, kind="c", nx=-48, ny=-34)
    rc.loc("unlockingAndLogging", 1040, 0, inv="op_clk <= 1", nx=-70, ny=-34, ix=-40, iy=18)
    rc.loc("scanning_barcodes", 1040, 220, inv="op_clk <= 1", nx=18, ny=-18, ix=18, iy=8)
    rc.loc("sorting_by_lifetime", 1040, 440, inv="op_clk <= 1", nx=-68, ny=18, ix=-40, iy=38)
    rc.loc("loading_into_analyzer", 560, 440, inv="op_clk <= 2", nx=-74, ny=-34, ix=-40, iy=18)
    rc.loc("COMPLETE_ENTER", 240, 440, kind="c", nx=-56, ny=-34)
    rc.loc("mission_complete", 0, 220, kind="c", nx=-130, ny=-8)
    rc.tr("idle", "PICKUP_ENTER", sync="pick_up_box?", lx=65, ly=-28)
    rc.tr("PICKUP_ENTER", "pick_up", sync="obs_rc[0]!", lx=320, ly=-28)
    rc.tr("pick_up", "UNLOCK_ENTER", sync="open_box[active_box]!", assign="op_clk = 0", lx=535, ly=-44)
    rc.tr("UNLOCK_ENTER", "unlockingAndLogging", sync="obs_rc[1]!", lx=850, ly=-28)
    rc.tr("unlockingAndLogging", "scanning_barcodes", guard="op_clk >= 1", sync="obs_rc[2]!", assign="op_clk = 0",
          lx=1058, ly=85)
    rc.tr("scanning_barcodes", "sorting_by_lifetime", guard="op_clk >= 1", sync="obs_rc[3]!",
          assign="sort_active_box(), op_clk = 0", lx=1058, ly=305)
    rc.tr("sorting_by_lifetime", "loading_into_analyzer", guard="op_clk >= 1", sync="obs_rc[4]!", assign="op_clk = 0",
          lx=745, ly=452)
    rc.tr("loading_into_analyzer", "loading_into_analyzer", guard="box_rem_qty[active_box] > 0 && op_clk >= 1",
          sync="load_sample[active_box]!", assign="op_clk = 0",
          nails=[(480, 560), (640, 560)], lx=410, ly=568)
    rc.tr("loading_into_analyzer", "COMPLETE_ENTER", guard="box_rem_qty[active_box] == 0",
          sync="finish_box[active_box]!", lx=295, ly=452)
    rc.tr("COMPLETE_ENTER", "mission_complete", sync="obs_rc[5]!", lx=25, ly=330)
    rc.tr("mission_complete", "idle", sync="release_station!", lx=-125, ly=100)
    ts.append(rc)

    # ---------------- HumanOperator ----------------
    ho = T("HumanOperator", None, "")
    ho.loc("away", 0, 0, nx=-18, ny=-34)
    ho.loc("present", 520, 0, nx=-26, ny=-34)
    ho.loc("working", 520, 280, inv="op_clk <= 4", nx=-28, ny=18, ix=-40, iy=38)
    ho.tr("away", "present", guard="can_toggle_presence", assign="human_present = true, can_toggle_presence = false",
          nails=[(260, -80)], lx=90, ly=-125)
    ho.tr("present", "away", guard="can_toggle_presence", assign="human_present = false, can_toggle_presence = false",
          nails=[(260, 80)], lx=90, ly=88)
    ho.tr("present", "working", sync="human_take?", assign="op_clk = 0",
          nails=[(610, 140)], lx=622, ly=120)
    ho.tr("working", "present", guard="op_clk >= 2", sync="human_done!", assign="op_clk = 0",
          nails=[(430, 140)], lx=300, ly=115)
    ts.append(ho)

    # ---------------- Observer REQ-01a (Time-constrained Response Globally) ----------------
    o1 = T("Obs_REQ01", "const box_id_t id", "clock c;")
    o1.loc("INIT", 0, 0, nx=-18, ny=-34)
    o1.loc("WAITING", 340, 0, inv="c <= T_LIFESPAN + 1", nx=-28, ny=-34, ix=-68, iy=18)
    o1.loc("CHECK", 340, 220, kind="c", nx=18, ny=-8)
    o1.loc("ERROR", 700, 0, nx=-22, ny=-34)
    o1.tr("INIT", "WAITING", sync="obs_locked[id]?", assign="c = 0", lx=115, ly=-44)
    o1.tr("WAITING", "CHECK", sync="obs_empty[id]?", lx=356, ly=100)
    o1.tr("CHECK", "INIT", guard="c <= T_LIFESPAN", assign="c = 0",
          nails=[(140, 220)], lx=65, ly=175)
    o1.tr("CHECK", "ERROR", guard="c > T_LIFESPAN",
          nails=[(560, 220)], lx=510, ly=175)
    o1.tr("WAITING", "ERROR", guard="c > T_LIFESPAN", lx=470, ly=-28)
    ts.append(o1)

    # ---------------- Observer REQ-03 (Universality Between) ----------------
    o3 = T("Obs_REQ03", "const box_id_t id", "bool p = false; // SampleBox(id).locked vale")
    o3.loc("OUT_SCOPE", 0, 0, nx=-38, ny=-34)
    o3.loc("IN_SCOPE", 420, 0, nx=-34, ny=-34)
    o3.loc("ERROR", 820, 0, nx=-22, ny=-34)
    o3.tr("OUT_SCOPE", "OUT_SCOPE", sync="obs_locked[id]?", assign="p = true",
          nails=[(-90, -100), (60, -100)], lx=-65, ly=-145)
    o3.tr("OUT_SCOPE", "OUT_SCOPE", sync="obs_open[id]?", assign="p = false",
          nails=[(-90, 100), (60, 100)], lx=-65, ly=110)
    o3.tr("OUT_SCOPE", "IN_SCOPE", guard="p", sync="obs_transit[id]?",
          nails=[(210, -45)], lx=155, ly=-90)
    o3.tr("OUT_SCOPE", "ERROR", guard="!p", sync="obs_transit[id]?",
          nails=[(410, -160)], lx=350, ly=-205)
    o3.tr("IN_SCOPE", "IN_SCOPE", sync="obs_locked[id]?", assign="p = true",
          nails=[(360, 100), (480, 100)], lx=365, ly=110)
    o3.tr("IN_SCOPE", "ERROR", sync="obs_open[id]?", lx=575, ly=-28)
    o3.tr("IN_SCOPE", "OUT_SCOPE", sync="obs_atlab[id]?",
          nails=[(210, 45)], lx=155, ly=55)
    ts.append(o3)

    # ---------------- Observer REQ-04 (Response Chain 1-N Globally, parameterized by box_id_t) ----------------
    o4 = T("Obs_REQ04", "const box_id_t id", "")
    o4.loc("INIT", 0, 0, nx=-18, ny=-34)
    o4.loc("WAIT_BUSY", 320, 0, nx=-38, ny=-34)
    o4.loc("WAIT_OPEN", 640, 0, nx=-38, ny=-34)
    o4.loc("ERROR", 320, 240, nx=-22, ny=18)
    o4.tr("INIT", "WAIT_BUSY", sync="obs_bas[id]?", lx=115, ly=-28)
    o4.tr("INIT", "ERROR", sync="obs_open[id]?", lx=55, ly=130)
    o4.tr("WAIT_BUSY", "WAIT_OPEN", sync="obs_busy[id]?", lx=435, ly=-28)
    o4.tr("WAIT_BUSY", "ERROR", sync="obs_open[id]?", lx=336, ly=110)
    o4.tr("WAIT_OPEN", "INIT", sync="obs_open[id]?",
          nails=[(320, -120)], lx=275, ly=-148)
    ts.append(o4)

    # ---------------- Observer REQ-05 (Response Chain 1-N Globally) ----------------
    o5 = T("Obs_REQ05", None, "int[0, 6] k = 0; // proximo elo esperado da cadeia")
    o5.loc("INIT", 0, 0, nx=-18, ny=-34)
    o5.loc("ACTIVE", 460, 0, nx=-24, ny=-34)
    o5.loc("ERROR", 920, 0, nx=-22, ny=-34)
    o5.tr("INIT", "ACTIVE", sync="obs_rc[0]?", assign="k = 1",
          nails=[(230, -40)], lx=180, ly=-85)
    for j in range(1, 6):
        ny = -260 + (j - 1) * 55
        o5.tr("INIT", "ERROR", sync=f"obs_rc[{j}]?",
              nails=[(460, ny)], lx=425, ly=ny - 24)
    for j in range(1, 6):
        if j < 5:
            ny = 120 + (j - 1) * 65
            o5.tr("ACTIVE", "ACTIVE", guard=f"k == {j}", sync=f"obs_rc[{j}]?", assign=f"k = {j+1}",
                  nails=[(390, ny), (530, ny)], lx=395, ly=ny + 6, dy=15)
        else:
            o5.tr("ACTIVE", "INIT", guard=f"k == {j}", sync=f"obs_rc[{j}]?", assign="k = 0",
                  nails=[(230, 50)], lx=175, ly=58)
    for j in range(0, 6):
        ny = -220 + j * 75
        o5.tr("ACTIVE", "ERROR", guard=f"k != {j}", sync=f"obs_rc[{j}]?",
              nails=[(690, ny)], lx=650, ly=ny - 22, dy=15)
    ts.append(o5)
    return ts


def make_queries(nboxes=2):
    return [
        ("A[] forall (i : box_id_t) not Obs_REQ01(i).ERROR",
         "REQ-01a Time-constrained Response Globally (Observer): locked -> empty em ate T_LIFESPAN (30 min)"),
        ("A[] forall (i : box_id_t) not SampleBox(i).expired",
         "REQ-01b Absence Globally (Formula Only, Padrao #1): nenhuma amostra entra em SampleBox(i).expired"),
        ("(SampleBox(1).locked and Transport(1).in_transit) --> (TrackSystem.box_at_station and active_box == 1)",
         "REQ-02 Response Globally (Formula Only, Padrao #11) - caixa 1"),
        ("(SampleBox(2).locked and Transport(2).in_transit) --> (TrackSystem.box_at_station and active_box == 2)",
         "REQ-02 Response Globally (Formula Only, Padrao #11) - caixa 2"),
        ("A[] forall (i : box_id_t) not Obs_REQ03(i).ERROR",
         "REQ-03 Universality Between (Observer): caixa permanece locked entre in_transit e at_lab"),
        ("A[] forall (i : box_id_t) not Obs_REQ04(i).ERROR",
         "REQ-04 Response Chain 1-N (Observer, indexado por caixa): ordem box_at_station -> station_busy -> open"),
        ("Obs_REQ04(1).WAIT_BUSY --> Obs_REQ04(1).INIT",
         "REQ-04 Response Chain 1-N (Observer): conclusao eventual da cadeia - caixa 1"),
        ("Obs_REQ04(2).WAIT_BUSY --> Obs_REQ04(2).INIT",
         "REQ-04 Response Chain 1-N (Observer): conclusao eventual da cadeia - caixa 2"),
        ("A[] not Obs_REQ05.ERROR",
         "REQ-05 Response Chain 1-N (Observer): ordem estrita das etapas do RobotController"),
        ("Obs_REQ05.ACTIVE --> Obs_REQ05.INIT",
         "REQ-05 Response Chain 1-N (Observer): conclusao eventual do ciclo do RobotController"),
        ("A[] not deadlock",
         "REQ-06 Ausencia de deadlock (verificacao estrutural nativa UPPAAL)"),
        ("A[] forall (i : box_id_t) forall (j : box_id_t) (((TrackSystem.BUSY_ROBOT or TrackSystem.BUSY_HUMAN) and active_box == i) imply not older_arrival[j][i])",
         "FIFO-01 Ordem estrita FIFO na estacao: nenhuma caixa ultrapassa outra que chegou antes"),
        ("A[] forall (i : box_id_t) (Obs_REQ01(i).WAITING imply Obs_REQ01(i).c <= 27)",
         "WCET-01 Limite superior verificado do tempo de ciclo no pior caso (c <= 27 min < 30 min)"),
        ("E<> (Obs_REQ01(1).WAITING and Obs_REQ01(1).c == 27)",
         "WCET-02 Atingibilidade exata do pior caso (supremo c == 27 min alcancavel)"),
        ("E<> HumanOperator.working",
         "WIT-01 Testemunha de alcancabilidade: operador humano processa uma caixa"),
        ("E<> (RobotController.loading_into_analyzer and box_rem_qty[active_box] == MAX_BATCH)",
         "WIT-02 Testemunha de alcancabilidade: robo inicia carregamento de lote maximo (4 amostras)"),
    ]


def write(out_path, sorting, nboxes=2):
    ts = build()
    queries = make_queries(nboxes)
    q = "\n".join(f"\t\t<query>\n\t\t\t<formula>{esc(f)}</formula>\n\t\t\t<comment>{esc(c)}</comment>\n\t\t</query>"
                  for f, c in queries)
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE nta PUBLIC '-//Uppaal Team//DTD Flat System 1.6//EN' 'http://www.it.uu.se/research/group/darts/uppaal/flat-1_6.dtd'>
<nta>
\t<declaration>{esc(declaration(sorting, nboxes))}</declaration>
{chr(10).join(t.xml() for t in ts)}
\t<system>system SampleBox, Transport, TrackSystem, RobotController, HumanOperator, Obs_REQ01, Obs_REQ03, Obs_REQ04, Obs_REQ05;</system>
\t<queries>
{q}
\t</queries>
</nta>
"""
    out_path.write_text(xml, encoding="utf-8")


if __name__ == "__main__":
    for old in OUT.glob("*.xml"):
        old.unlink()
    write(OUT / "LabSamples_Mission.xml", True, nboxes=2)
    write(OUT / "LabSamples_Counterexample.xml", False, nboxes=2)
    print("Generated 2 XML models in", OUT)
