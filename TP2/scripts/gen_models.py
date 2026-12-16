import pathlib

OUT = pathlib.Path(r"C:\Users\andrp\Documents\Programming\UNB\PPGI\TP2\modelos_uppaal")
OUT.mkdir(parents=True, exist_ok=True)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class T:
    def __init__(self, name, param=None, decl=""):
        self.name, self.param, self.decl = name, param, decl
        self.locs, self.trs, self.init = [], [], None

    def loc(self, name, x, y, inv=None, kind=None):
        lid = f"{self.name}_{name}"
        self.locs.append((lid, name, x, y, inv, kind))
        if self.init is None:
            self.init = lid
        return lid

    def tr(self, s, d, select=None, guard=None, sync=None, assign=None):
        self.trs.append((f"{self.name}_{s}", f"{self.name}_{d}", select, guard, sync, assign))

    def xml(self):
        o = ["\t<template>", f"\t\t<name>{self.name}</name>"]
        if self.param:
            o.append(f"\t\t<parameter>{esc(self.param)}</parameter>")
        o.append(f"\t\t<declaration>{esc(self.decl)}</declaration>")
        for lid, name, x, y, inv, kind in self.locs:
            o.append(f'\t\t<location id="{lid}" x="{x}" y="{y}"><name x="{x-20}" y="{y-30}">{name}</name>')
            if inv:
                o.append(f'\t\t\t<label kind="invariant" x="{x-20}" y="{y+15}">{esc(inv)}</label>')
            if kind == "u":
                o.append("\t\t\t<urgent/>")
            if kind == "c":
                o.append("\t\t\t<committed/>")
            o.append("\t\t</location>")
        o.append(f'\t\t<init ref="{self.init}"/>')
        for s, d, sel, g, sy, a in self.trs:
            o.append(f'\t\t<transition><source ref="{s}"/><target ref="{d}"/>')
            for kind, val in (("select", sel), ("guard", g), ("synchronisation", sy), ("assignment", a)):
                if val:
                    o.append(f'\t\t\t<label kind="{kind}">{esc(val)}</label>')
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
    sb.loc("empty", 0, 0)
    sb.loc("LOCKED_ENTER", 150, 0, kind="c")
    sb.loc("DISPATCH", 300, 0, kind="c")
    sb.loc("locked", 450, 0)
    sb.loc("OPEN_ENTER", 450, 150, kind="c")
    sb.loc("open", 300, 300)
    sb.loc("expired", 450, 300)
    sb.loc("EMPTY_ENTER", 0, 150, kind="c")
    sb.tr("empty", "LOCKED_ENTER",
          select="qty : batch_size_t, seed : catalog_idx_t",
          guard="ready_to_dispatch[id]",
          assign="ready_to_dispatch[id] = false, elapsed_time[id] = 0, draw_box_samples(id, qty, seed)")
    sb.tr("LOCKED_ENTER", "DISPATCH", sync="obs_locked[id]!")
    sb.tr("DISPATCH", "locked", sync="dispatch[id]!")
    sb.tr("locked", "OPEN_ENTER", sync="open_box[id]?")
    sb.tr("locked", "OPEN_ENTER", guard="active_box == id", sync="human_take?")
    sb.tr("OPEN_ENTER", "open", sync="obs_open[id]!")
    sb.tr("open", "open", guard="elapsed_time[id] <= next_sample_ttl(id)", sync="load_sample[id]?",
          assign="pop_sample(id)")
    sb.tr("open", "expired", guard="elapsed_time[id] > next_sample_ttl(id)", sync="load_sample[id]?",
          assign="pop_sample(id)")
    sb.tr("expired", "expired", sync="load_sample[id]?", assign="pop_sample(id)")
    sb.tr("open", "EMPTY_ENTER", sync="finish_box[id]?", assign="clear_box_samples(id), elapsed_time[id] = 0")
    sb.tr("expired", "EMPTY_ENTER", sync="finish_box[id]?", assign="clear_box_samples(id), elapsed_time[id] = 0")
    sb.tr("open", "EMPTY_ENTER", guard="active_box == id", sync="human_done?", assign="clear_box_samples(id), elapsed_time[id] = 0")
    sb.tr("EMPTY_ENTER", "empty", sync="obs_empty[id]!")
    ts.append(sb)

    # ---------------- Transport ----------------
    # Monitorable states: idle, fetching_samples, in_transit, at_lab
    tp = T("Transport", "const box_id_t id", "")
    tp.loc("idle", 0, 0)
    tp.loc("fetching_samples", 120, 0, kind="u")
    tp.loc("TRANSIT_ENTER", 240, 0, kind="c")
    tp.loc("in_transit", 360, 0, inv="elapsed_time[id] <= 5")
    tp.loc("ATLAB_ENTER", 480, 0, kind="c")
    tp.loc("at_lab", 480, 150)
    tp.tr("idle", "fetching_samples", sync="req_delivery[id]?", assign="ready_to_dispatch[id] = true")
    tp.tr("fetching_samples", "TRANSIT_ENTER", sync="dispatch[id]?")
    tp.tr("TRANSIT_ENTER", "in_transit", sync="obs_transit[id]!")
    tp.tr("in_transit", "ATLAB_ENTER", guard="elapsed_time[id] >= 3", sync="arrive_lab[id]!")
    tp.tr("ATLAB_ENTER", "at_lab", sync="obs_atlab[id]!")
    tp.tr("at_lab", "idle", sync="finish_box[id]?")
    tp.tr("at_lab", "idle", guard="active_box == id", sync="human_done?")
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
    tk.loc("idle", 0, 0)
    tk.loc("collecting_samples", 120, -120, kind="u")
    tk.loc("requesting_delivery", 240, -120)
    tk.loc("BAS_ENTER", 150, 0, kind="c")
    tk.loc("box_at_station", 300, 0, kind="u")
    tk.loc("BUSY_ROBOT", 200, 150, kind="c")
    tk.loc("BUSY_HUMAN", 400, 150, kind="c")
    tk.loc("station_busy", 300, 300)
    tk.tr("idle", "collecting_samples", select="i : box_id_t", guard="!box_in_pipeline[i]",
          assign="collecting_id = i, box_in_pipeline[i] = true")
    tk.tr("idle", "BAS_ENTER", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)")
    tk.tr("collecting_samples", "requesting_delivery", sync="req_delivery[collecting_id]!", assign="collecting_id = 1")
    tk.tr("requesting_delivery", "collecting_samples", select="i : box_id_t", guard="!box_in_pipeline[i]",
          assign="collecting_id = i, box_in_pipeline[i] = true")
    tk.tr("requesting_delivery", "BAS_ENTER", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)")
    tk.tr("BAS_ENTER", "box_at_station", sync="obs_bas[active_box]!")
    tk.tr("box_at_station", "box_at_station", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)")
    tk.tr("box_at_station", "BUSY_ROBOT", sync="obs_busy[active_box]!")
    tk.tr("box_at_station", "BUSY_HUMAN", guard="human_present", sync="obs_busy[active_box]!")
    tk.tr("BUSY_ROBOT", "station_busy", sync="pick_up_box!", assign="mark_served(active_box)")
    tk.tr("BUSY_HUMAN", "station_busy", sync="human_take!", assign="mark_served(active_box)")
    # Independent clinical-floor requests while station is busy (decoupled arrival stream)
    tk.tr("station_busy", "station_busy", select="i : box_id_t", guard="!box_in_pipeline[i]",
          sync="req_delivery[i]!", assign="box_in_pipeline[i] = true")
    tk.tr("station_busy", "station_busy", select="i : box_id_t", sync="arrive_lab[i]?", assign="enqueue(i)")
    tk.tr("station_busy", "idle", guard="q_size == 1", sync="release_station?", assign="dequeue()")
    tk.tr("station_busy", "idle", guard="q_size == 1", sync="human_done?", assign="dequeue()")
    tk.tr("station_busy", "BAS_ENTER", guard="q_size > 1", sync="release_station?", assign="dequeue()")
    tk.tr("station_busy", "BAS_ENTER", guard="q_size > 1", sync="human_done?", assign="dequeue()")
    ts.append(tk)

    # ---------------- RobotController ----------------
    rc = T("RobotController", None, "")
    rc.loc("idle", 0, 0)
    rc.loc("PICKUP_ENTER", 120, 0, kind="c")
    rc.loc("pick_up", 240, 0, kind="u")
    rc.loc("UNLOCK_ENTER", 360, 0, kind="c")
    rc.loc("unlockingAndLogging", 480, 0, inv="op_clk <= 1")
    rc.loc("scanning_barcodes", 600, 150, inv="op_clk <= 1")
    rc.loc("sorting_by_lifetime", 480, 300, inv="op_clk <= 1")
    rc.loc("loading_into_analyzer", 240, 300, inv="op_clk <= 2")
    rc.loc("COMPLETE_ENTER", 120, 300, kind="c")
    rc.loc("mission_complete", 0, 150, kind="c")
    rc.tr("idle", "PICKUP_ENTER", sync="pick_up_box?")
    rc.tr("PICKUP_ENTER", "pick_up", sync="obs_rc[0]!")
    rc.tr("pick_up", "UNLOCK_ENTER", sync="open_box[active_box]!", assign="op_clk = 0")
    rc.tr("UNLOCK_ENTER", "unlockingAndLogging", sync="obs_rc[1]!")
    rc.tr("unlockingAndLogging", "scanning_barcodes", guard="op_clk >= 1", sync="obs_rc[2]!", assign="op_clk = 0")
    rc.tr("scanning_barcodes", "sorting_by_lifetime", guard="op_clk >= 1", sync="obs_rc[3]!",
          assign="sort_active_box(), op_clk = 0")
    rc.tr("sorting_by_lifetime", "loading_into_analyzer", guard="op_clk >= 1", sync="obs_rc[4]!", assign="op_clk = 0")
    rc.tr("loading_into_analyzer", "loading_into_analyzer", guard="box_rem_qty[active_box] > 0 && op_clk >= 1",
          sync="load_sample[active_box]!", assign="op_clk = 0")
    rc.tr("loading_into_analyzer", "COMPLETE_ENTER", guard="box_rem_qty[active_box] == 0",
          sync="finish_box[active_box]!")
    rc.tr("COMPLETE_ENTER", "mission_complete", sync="obs_rc[5]!")
    rc.tr("mission_complete", "idle", sync="release_station!")
    ts.append(rc)

    # ---------------- HumanOperator ----------------
    ho = T("HumanOperator", None, "")
    ho.loc("away", 0, 0)
    ho.loc("present", 300, 0)
    ho.loc("working", 300, 200, inv="op_clk <= 4")
    ho.tr("away", "present", guard="can_toggle_presence", assign="human_present = true, can_toggle_presence = false")
    ho.tr("present", "away", guard="can_toggle_presence", assign="human_present = false, can_toggle_presence = false")
    ho.tr("present", "working", sync="human_take?", assign="op_clk = 0")
    ho.tr("working", "present", guard="op_clk >= 2", sync="human_done!", assign="op_clk = 0")
    ts.append(ho)

    # ---------------- Observer REQ-01a (Time-constrained Response Globally) ----------------
    o1 = T("Obs_REQ01", "const box_id_t id", "clock c;")
    o1.loc("INIT", 0, 0)
    o1.loc("WAITING", 200, 0, inv="c <= T_LIFESPAN + 1")
    o1.loc("CHECK", 200, 150, kind="c")
    o1.loc("ERROR", 400, 0)
    o1.tr("INIT", "WAITING", sync="obs_locked[id]?", assign="c = 0")
    o1.tr("WAITING", "CHECK", sync="obs_empty[id]?")
    o1.tr("CHECK", "INIT", guard="c <= T_LIFESPAN", assign="c = 0")
    o1.tr("CHECK", "ERROR", guard="c > T_LIFESPAN")
    o1.tr("WAITING", "ERROR", guard="c > T_LIFESPAN")
    ts.append(o1)

    # ---------------- Observer REQ-03 (Universality Between) ----------------
    o3 = T("Obs_REQ03", "const box_id_t id", "bool p = false; // SampleBox(id).locked vale")
    o3.loc("OUT_SCOPE", 0, 0)
    o3.loc("IN_SCOPE", 250, 0)
    o3.loc("ERROR", 500, 0)
    o3.tr("OUT_SCOPE", "OUT_SCOPE", sync="obs_locked[id]?", assign="p = true")
    o3.tr("OUT_SCOPE", "OUT_SCOPE", sync="obs_open[id]?", assign="p = false")
    o3.tr("OUT_SCOPE", "IN_SCOPE", guard="p", sync="obs_transit[id]?")
    o3.tr("OUT_SCOPE", "ERROR", guard="!p", sync="obs_transit[id]?")
    o3.tr("IN_SCOPE", "IN_SCOPE", sync="obs_locked[id]?", assign="p = true")
    o3.tr("IN_SCOPE", "ERROR", sync="obs_open[id]?")
    o3.tr("IN_SCOPE", "OUT_SCOPE", sync="obs_atlab[id]?")
    ts.append(o3)

    # ---------------- Observer REQ-04 (Response Chain 1-N Globally, parameterized by box_id_t) ----------------
    o4 = T("Obs_REQ04", "const box_id_t id", "")
    o4.loc("INIT", 0, 0)
    o4.loc("WAIT_BUSY", 200, 0)
    o4.loc("WAIT_OPEN", 400, 0)
    o4.loc("ERROR", 200, 150)
    o4.tr("INIT", "WAIT_BUSY", sync="obs_bas[id]?")
    o4.tr("INIT", "ERROR", sync="obs_open[id]?")
    o4.tr("WAIT_BUSY", "WAIT_OPEN", sync="obs_busy[id]?")
    o4.tr("WAIT_BUSY", "ERROR", sync="obs_open[id]?")
    o4.tr("WAIT_OPEN", "INIT", sync="obs_open[id]?")
    ts.append(o4)

    # ---------------- Observer REQ-05 (Response Chain 1-N Globally) ----------------
    o5 = T("Obs_REQ05", None, "int[0, 6] k = 0; // proximo elo esperado da cadeia")
    o5.loc("INIT", 0, 0)
    o5.loc("ACTIVE", 250, 0)
    o5.loc("ERROR", 500, 0)
    o5.tr("INIT", "ACTIVE", sync="obs_rc[0]?", assign="k = 1")
    for j in range(1, 6):
        o5.tr("INIT", "ERROR", sync=f"obs_rc[{j}]?")
    for j in range(1, 6):
        if j < 5:
            o5.tr("ACTIVE", "ACTIVE", guard=f"k == {j}", sync=f"obs_rc[{j}]?", assign=f"k = {j+1}")
        else:
            o5.tr("ACTIVE", "INIT", guard=f"k == {j}", sync=f"obs_rc[{j}]?", assign="k = 0")
    for j in range(0, 6):
        o5.tr("ACTIVE", "ERROR", guard=f"k != {j}", sync=f"obs_rc[{j}]?")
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
