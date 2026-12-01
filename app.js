/* 公共施設　俯瞰と主観（自治体ごとの値は city.json。江東区は site/data/koto/city.json）
 *
 * 構成（このファイルを上から下へ）
 *   1. 定数と、自治体の設定（applyCity が city.json から決める値）
 *   2. 状態（state は1つのオブジェクト。変えるときは setState(patch)、すると render() が走る）
 *   3. 要素と地図の入れ物（レイヤー）
 *   4. データの読み込み（起動：cities.json → 選んだ自治体の city.json → その自治体のデータ。自治体は URL の ?city=<id>）
 *   5. 地図：配置（layout）、描画（drawGeometry）、拡大・移動（zoom と camera）
 *   6. render()：renderHeader / syncLayout / renderFilter / renderCamera /
 *        renderOverviewMap / renderOverviewPanel /
 *        renderSubjectiveMap / renderSubjectivePanel / updatePlaceLabels（地名）
 *      主観視点のパネルは renderCircle（円との比較）、renderCompare（区内全体との比較）、renderList（一覧）
 *   7. 入力（ボタン、キー、地図のクリック）
 *   8. 起動
 *
 * 画面仕様 v0.2（notes/ui-spec.md）に合わせた構成：
 *   - 見出しの数字は #sec-headline の1か所だけ。俯瞰も主観も同じ要素に書く（同じ位置・同じ大きさ）。
 *   - パネルの整理（notes/ui-spec.md「パネルの整理」）：主観視点は 見出しの数字と円との比較（#sec-headline の中の #sec-circle）→ タブ #panel-tabs（届く施設｜区内全体との比較。state.panelTab）
 *     → 選んでいるタブの中身（#ppanel-reach：絞り込みと一覧、#ppanel-compare：「対象：…」の行と比較）。地図の記号の凡例は地図の左下（#subj-legend）。
 *     地点が未選択・歩ける道がないとき（subjectiveMessage）は、見出しの位置の案内だけを出し、タブは出さない（絞り込みはパネル直下に残る）。
 *     町丁目の比較は 見出しの数字 → 絞り込み（折りたたみ #blocks-filter）→ 町丁目の一覧（読み方の1行と、折りたたみ #blocks-notes）。
 *     #sec-filter は1つだけで、placeFilter() が視点に合わせて置き場所を変える（俯瞰：パネル直下、主観：#ppanel-reach の先頭、町丁目の比較：#blocks-filter の中）。
 *   - 絞り込みのボタンは1組だけ。俯瞰は横棒つき、主観は小さなボタンの折り返し（CSS が body[data-view] で切り替える）。
 *   - 計算の入口は window.KotoApp（末尾）。getFacilityMask()は絞り込み後の 0/1 の Uint8Array。
 *   - 区内全体との比較は、基準（state.basis：人口 | 面積）と、人口基準のときの年代（state.age：全年齢 | 15歳未満 | 15〜64歳 | 65歳以上 | 75歳以上）で重みを決める。
 *     人口は gridReach.weight、面積は gridReach.ok、年代は ageWeights()（KotoWalk.weightsFor に各町丁目の age の値を渡す。年代ごとに1回だけ作る）。
 *     面積基準にしても state.age は変えない（年代のボタンを見えなくするだけ。行の高さは保つ）。
 *     図の縦軸の名前は、基準・年代によらず図の左上に横書き1行。図の下の注記は基準と年代ごとに決まった1行を常に出す（COMPARE_NOTES）。
 *     基準や年代を切り替えても、図の大きさとその下の要素の位置が変わらないよう、文の高さは全パターンの最大に、注記の高さは3つの最大にそろえる。
 *   - 大区分のボタンにカーソルを重ねる（キーボードでフォーカスする）と、#pop に小区分と件数を出す（catCounts() と同じ範囲で数える）。
 *     届く施設の一覧で名前が「…」で省略されているときも、カーソルを重ねると #pop に全体を出す。
 *   - 地図に描くものは layers.roads（道）と layers.subjective（点・円）。どちらも拡大・移動の g の中にあり、
 *     座標は projection([lon, lat]) の値。点の r は 1/k 倍、線は vector-effect: non-scaling-stroke。
 *   - 町丁目の比較（切り替えの外の補足の画面、state.view === 'blocks'。上段の右端のボタンか 3 キーで入り、もう一度押すと入る前の視点に戻る）：155 町丁目それぞれの「歩いて N 分で届く施設数」の中央値・最小・最大を並べる。
 *     値は KotoWalk.blockStats(grid, gridReach.ok, countReach(...), 町丁目の数)（computeBlocks()。分数・絞り込み・gridReach が変わったときだけ計算し直す）。
 *     地図は町丁目の面を中央値の5段階で塗り分け（class choro-0〜4、色は CSS の変数。人口 0 の町丁目は灰色に斜線、class is-nopop。順位・見出し・色の区切りは人が住む町丁目だけで決める）、パネルは見出し・絞り込み・一覧（#blocks-list）。
 *     行・面のクリックは、その町丁目の代表点（cx, cy）を地点にして主観視点へ移る。
 *     チャート（state.blockDisplay === 'chart'）：地図の場所（#map）に、地図の代わりに図（svg#blocks-chart）を出す（drawBlocksChart）。
 *       並び・順位・色の段階・値は computeBlocks() の rows / orders / bins をそのまま使う（地図と一覧と同じ判定）。ツールチップは blockTooltipText()、強調は highlightBlock()、クリックは selectBlock()。
 *       凡例は図の下（placeBlocksLegend）。図は render() のたびに、#map の大きさで描き直す。
 *   - 自治体（notes/ui-spec.md「自治体の切り替えと、車の物差し」）：上段の見出しの自治体名は <select id="city-select">（renderCityTitle）。選ぶと ?city=<id> で読み込み直す。
 *     物差しは city.json の travel.mode：walk は費用が距離（m。上限 = 分数 × mPerMin、円の半径も同じ）、car は費用が所要時間（秒。上限 = 分数 × 60、
 *     円の半径 = 分数 × circleKmh）。costLimit・circleRadiusM・walkMinutes が換算し、computeSubjective の maxM は費用、radiusM は円の半径（m）。
 *     人口が mesh（population.method）のときは、比較の地点を mesh.json のメッシュの中心にし（gridFromMesh）、基準は人口だけ。注記の人数は walk.unlinkedPop。
 *   - 手段の切り替え（city.json の travels が2つ以上。神山町は車｜徒歩）：state.mode。setState({mode}) が applyTravel() で上の物差しと文言を入れ替える
 *     （分数は同じ分数があれば保つ）。グラフ・施設の結びつけ・全体との比較（gridReach）は手段ごと（travelRecs）で、最初に使ったときに作る
 *     （buildGraph・ensureGrid。徒歩は net.json を cost: 'meters' で）。見出しの数字の下に、もう一方の手段の数（renderOtherMode）。
 *     データの注意（city.json の notes）：俯瞰は #city-notes-list、主観は折りたたみ #city-notes（renderCityNotes）。
 *   - 地名（layers.places）：町名 45 と町丁目名 155 の text を1回だけ作り、倍率 k が placeSwitchK 以上のときは町丁目名、
 *     未満のときは町名を出す。文字の大きさと縁取りは 1/k 倍にして、画面上で 14px に保つ。
 *     どれを出すかは updatePlaceLabels() が、拡大・移動のたびに、人口の多い順に、画面上の外接矩形が
 *     すでに出すもの（周辺の区名、地点のラベル、地図の左上のボタン）と交差しないものだけ選ぶ。
 */
(function () {
  'use strict';

  // ---------- 1. 定数 ----------

  // 自治体の一覧と、自治体ごとのデータの場所（data/<id>/）。ファイル名は自治体によらず同じ
  const CITIES_URL = 'cities.json';
  const DATA_FILES = {
    city: 'city.json',
    facilities: 'facilities.json',
    blocks: 'blocks.geojson',
    ward: 'ward.geojson',
    neighbors: 'neighbors.geojson',
    walk: 'walk.json',       // 徒歩の道（travel.mode が walk）
    net: 'net.json',         // 車の道（travel.mode が car。辺ごとの所要時間 t つき）
    mesh: 'mesh.json'        // メッシュ人口（population.method が mesh）
  };
  const dataUrl = (id, key) => 'data/' + id + '/' + DATA_FILES[key];

  // 距離の式は notes/data-contract.md と同じ。経度1度の長さは city.json の lat0 で決める（walk.js の mPerDegLon と同じ式）
  const M_PER_DEG_LAT = 110940;

  // ---- 自治体の設定：ここから applyCity() が決める値（city.json を読む前は空）
  let city = null;                 // 読み込んだ city.json
  let URLS = {};                   // データの場所
  let M_PER_DEG_LON = NaN;         // 経度1度の長さ（m）
  let SPEED_M_PER_MIN = NaN;       // 移動の速さ（m/分）。travel.mPerMin（徒歩のとき。車のときは NaN）
  let TRAVEL_MODE = 'walk';        // 'walk'（費用は距離 m）| 'car'（費用は所要時間 秒）。travel.mode
  let COST_PER_MIN = NaN;          // 1分あたりの費用：徒歩は mPerMin（m）、車は 60（秒）。届くかどうかの上限 = 分数 × COST_PER_MIN
  let CIRCLE_M_PER_MIN = NaN;      // 直線距離の円の半径（m）÷ 分数：徒歩は mPerMin、車は circleKmh × 1000 ÷ 60
  let MESH = false;                // 人口がメッシュ（population.method が mesh）。比較の地点はメッシュの中心、基準は人口だけ
  let TRAVEL_TEXT = {};            // 移動の手段ごとの文言（roads：「歩ける道」、listOrder：「歩く分数の短い順」、network：「歩行者ネットワーク」）
  let MINUTE_CHOICES = [];         // 選べる分数。travel.minutes
  let LABEL_NEIGHBORS = new Set(); // 名前を地図に添える周辺の市区町村（画面内に代表点が入るものだけ描く）。neighborLabels
  let GRID_STEP_M = NaN;           // 区内全体との比較に使う格子点の間隔。gridStepM
  let GRID_MAX_M = NaN;            // gridReach の上限（選べる最大の分数 × COST_PER_MIN。費用の単位：徒歩は m、車は秒）
  let WORDS = {};                  // 文言の言い分け（words と、そこから作る語）
  let AGE_CHOICES = [];            // 人口基準のときに選べる年代（人口に年代の項目がないときは「全年齢」だけ）
  let COMPARE_NOTES = {};          // 図の下に出す注記（基準と年代ごとに決まった1行）
  let SCOPE_NOTE = {};
  let LEGEND_ITEMS = [];           // 地図の左下の凡例（主観視点）。CSS の .key-〜 が記号の見た目
  // 手段（city.json の travels。なければ travel の1つだけ）。上の TRAVEL_MODE〜LEGEND_ITEMS と WORDS.verb は、いま選んでいる手段（state.mode）の値で、
  // applyTravel() が手段を変えるたびに入れ替える。手段ごとの値は TRAVEL_PARAMS（mode → travelParams() の結果）
  let TRAVELS = [];                // [{mode, label, verb, minutes, ...}]（city.json の travels の順。切り替えのボタンもこの順）
  let TRAVEL_PARAMS = new Map();
  let CUR_TRAVEL = null;           // いまの手段の travels の項目
  let CITY_NOTES = [];             // データの注意（city.json の notes。なければ空で、注意は出さない）

  const QUESTIONS = {
    overview: { who: '行政の問い', text: '施設の配置に偏りはないか' },
    // gloss：その問いを言いかえた、より普遍的な問い。「私の近くに何があるか」は、
    // 題材（施設と徒歩圏）を離れれば「このデータは、私にとってどんな意味があるか」という問いになる
    subjective: { who: '住民の問い', text: '私の近くに何があるか', gloss: '言いかえると、私にとってどんな意味があるか' },
    // 町丁目の比較：主観視点で見た「ここ」の数字を区全体に置き直す。問いは俯瞰の側（行政の問い）
    blocks: { who: '行政の問い', text: 'どの町が届きにくいか' }
  };

  const BASIS_CHOICES = [
    { key: 'pop', label: '人口' },
    { key: 'area', label: '面積' }
  ];
  // 人口基準のときに選べる年代（blocks.geojson の age のキー）。ageChoices(resident) が who に「区民」などの語を入れる。
  // who は文の主語と、図の縦軸の名前に使う
  const ageChoices = (resident) => [
    { key: 'all', label: '全年齢', who: resident },
    { key: 'u15', label: '15歳未満', who: '15歳未満の' + resident },
    { key: 'a15_64', label: '15〜64歳', who: '15〜64歳の' + resident },
    { key: 'a65', label: '65歳以上', who: '65歳以上の' + resident },
    { key: 'a75', label: 'うち75歳以上', who: '75歳以上の' + resident }    // ボタンの文字は「うち」つき（65歳以上の内数）。文の主語と縦軸の名前は「75歳以上の区民」など
  ];
  const BLOCK_NA_TEXT = '計算できません';     // 町丁目内に計算できる地点（gridReach.ok = 1 の格子点）が1つもないとき
  const BLOCK_LEVELS = 5;                    // 中央値の塗り分けの段階
  const BLOCK_FEW_MAX = 5;                   // 人が住む町丁目の中央値の最大値がこれ未満のときは 1 件刻み
  const BLOCK_LOW_TEXT = '1 未満';             // 凡例の1段目（中央値が 1 未満）
  const BLOCK_NOPOP_TEXT = '人口 0（順位なし）';   // 凡例の斜線の見本
  const CATS_NONE_TEXT = '大区分を1つ以上選ぶと、比較を表示します';
  // 町丁目の比較のチャート（寸法はすべて画面上の px。図は #map の大きさで描き、1 単位 = 1px）
  const CHART_FONT_PX = 15;          // 目盛りの数値・軸の名前・町丁目名の文字（仕様：目盛りは 15px 以上、そのほかは 14px 以上）
  const CHART_TOP_PX = 34;           // 図の上の余白のうち、軸の名前の1行ぶん。町丁目名の行（CHART_LABEL_ROWS 行）は、この下に足す
  const CHART_LABEL_ROWS = 2;        // 印の上に町丁目名を書く行の数（名前どうしが同じ場所に集まるとき、1行上げて置ける）
  const CHART_BOTTOM_PX = 38;        // 横軸の下の余白：並びの向きと「人口 0」の1行
  const CHART_RIGHT_PX = 10;
  const CHART_GAP_PX = 16;           // 人が住む町丁目と、人口 0 の町丁目のまとまりのあいだ
  const CHART_LABEL_H = 22;          // 町丁目名の1行の高さ（15px の文字の外接矩形が収まる高さ）
  const CHART_AXIS_TITLE = '届く施設数（点＝町内の中央値、線＝最小〜最大）';
  const CHART_NOPOP_TEXT = '人口 0';
  const CHART_HERE_PREFIX = 'いまの地点：';
  // 主観視点のタブ（パネルの整理）。順は左から右。矢印キーで隣へ移る
  const PANEL_TABS = ['reach', 'compare'];
  const TARGET_NAMES_MAX = 3;        // 「対象：…」の行に書く大区分の名前の数（4つ以上のときは、3つまで書いて「ほか」）

  // 地名（地図の上の文字）
  const PLACE_FONT_PX = 14;      // 画面上の文字の大きさ。地図を拡大・縮小しても変えない
  const PLACE_HALO_PX = 3;       // 白い縁取りの太さ（画面上）
  const PLACE_PAD_PX = 2;        // 文字どうしの間に空ける余白（画面上）
  // 町丁目名に切り替えるのは、選べる最大の分数の円（半径 = 分数 × 速さ）が収まる表示から（layout）
  const PLACE_SWITCH_MARGIN = 0.9;   // 切り替える倍率 = 15分の円が収まる倍率 × 0.9（そのすぐ手前でも町丁目名のまま。浮動小数点の誤差も吸収）
  const FIT_RATIO = 0.42;        // 円が収まる表示：円の半径が、地図の短い辺の 42%（cameraTarget と placeSwitchK で共通）
  // 町丁目名から末尾の「○丁目」を除くと町名になる（丁目のない町丁目は、町丁目名がそのまま町名）
  const townOf = (name) => name.replace(/[〇一二三四五六七八九十]+丁目$/, '');
  const BLOCK_PROMPT = '町丁目から選ぶ';

  const CLICK_DISTANCE = 4;      // d3.zoom：このピクセル数までの動きはクリック（地点の選択）として扱う
  const ANIM_MS = 600;
  const fmt = (n) => Number(n).toLocaleString('ja-JP');

  // ---------- 2. 状態 ----------

  const state = {
    view: 'overview',      // 'overview'（俯瞰）| 'subjective'（主観）| 'blocks'（町丁目の比較。切り替えの外、上段の右端のボタン #btn-blocks から入る）
    blocksFrom: 'overview', // 町丁目の比較に入る前の視点（'overview' | 'subjective'）。#btn-blocks と 3 キーをもう一度押すと、ここへ戻る
    blockSort: 'desc',     // 町丁目の比較の一覧の並び：'desc'（多い順）| 'asc'（少ない順）
    panelTab: 'reach',     // 主観視点のパネルのタブ：'reach'（届く施設。既定）| 'compare'（区内全体との比較）。地点・分数・視点を変えても保つ
    blockDisplay: 'map',   // 町丁目の比較で、地図の場所に出すもの：'map'（地図）| 'chart'（チャート）。町丁目の比較を出入りしても保つ（俯瞰・主観では常に地図）
    cats: new Set(),       // 選ばれている大区分（読み込み後に全部入れる）
    mode: 'walk',          // 移動の手段（city.json の travels の mode。既定は先頭。applyCity が決める）。地点・分数・視点を変えても保つ
    minutes: NaN,          // 移動の分数（いまの手段の minutes のどれか。既定はその手段の defaultMinutes。手段を変えたとき、同じ分数がなければその手段の既定にする）
    point: null,           // null | {lon, lat, preset: 町丁目名 | null}。ラベルはその地点の町丁目名（pointLabel）
    basis: 'pop',          // 区内全体との比較の基準：'pop'（人口）| 'area'（面積）
    age: 'all',            // 人口基準のときの年代：'all' | 'u15' | 'a15_64' | 'a65' | 'a75'（面積基準にしても保つ）
    labels: true           // 自治体内の地名を出すか（周辺の市区町村名は常に出す）
  };

  // 読み込んだデータ
  const data = {
    facilities: [],        // facilities.json（配列の添字 = id - 1）
    blocks: null,          // blocks.geojson
    ward: null,            // ward.geojson
    neighbors: null,       // neighbors.geojson
    catList: [],           // [{name, count}] 件数の多い順
    presets: [],           // [{name, lon, lat}]
    blockList: []          // [{name, lon, lat, town}] blocks.geojson の順（町丁目のドロップダウン）
  };

  let loaded = false;

  // 主観視点の計算の入れ物。グラフと町全体との比較の計算結果は手段ごと（travelRecs）で、その手段を最初に使ったときに作って持っておく
  // （ensureGraph・ensureGrid）。walk.graph などは、いまの手段（state.mode）の値を返す
  const travelRecs = new Map();     // mode → {graph, snap, gridReach, gridStatus, gridMs, graphMs, unlinkedPop}
  const travelRec = (mode) => {
    if (!travelRecs.has(mode)) {
      travelRecs.set(mode, { graph: null, snap: null, gridReach: null, gridStatus: 'idle', gridMs: NaN, graphMs: NaN, unlinkedPop: 0 });
    }
    return travelRecs.get(mode);
  };
  const walk = {
    netJson: null,         // 読み込んだ道のネットワーク（まだ作っていない手段のグラフのために持っておく。全部の手段のグラフを作ったら捨てる）
    grid: null,            // 比較の地点（KotoWalk.buildGrid か gridFromMesh の結果。手段によらず同じ）
    error: null,           // 読み込み・計算の失敗の説明
    get graph() { return travelRec(state.mode).graph; },            // KotoWalk.createGraph の結果
    get snap() { return travelRec(state.mode).snap; },              // KotoWalk.snapFacilities の結果
    get gridReach() { return travelRec(state.mode).gridReach; },    // KotoWalk.gridReach の結果（上限 GRID_MAX_M）。重みは gridReach.weight（人口）と gridReach.ok（面積）
    get gridStatus() { return travelRec(state.mode).gridStatus; },  // 'idle' | 'computing' | 'ready' | 'error'
    get gridMs() { return travelRec(state.mode).gridMs; },          // gridReach にかかった時間（ミリ秒。確認用）
    get unlinkedPop() { return travelRec(state.mode).unlinkedPop; } // 道に結びつけられない地点（gridReach.ok = 0）の人口の合計
  };
  const subjCaches = new Map();   // 手段ごとの、地点と分数の計算結果（絞り込みでは計算し直さない）
  let ageWeightsCache = null;  // 年代ごとの格子点の重み {gridReach, byKey}（gridReach が変わったら作り直す。絞り込み・地点・分数には依存しない）
  let blocksCache = null;  // 町丁目の比較の計算結果（computeBlocks）。gridReach・分数・絞り込みが変わるまで使い回す
  let blocksListKey = null;   // 一覧を最後に作ったときの条件（同じなら作り直さない）
  let blocksListSort = null;  // 一覧を最後に作ったときの並び（変わったら先頭、または「いまの地点」の行へスクロールし直す）
  let blocksPainted = false;  // 地図の町丁目を中央値で塗り分けているか
  let chartSvg = null;        // チャートの svg#blocks-chart（d3 の選択。チャートのときだけ DOM にある）
  let chartInfo = null;       // いま描いているチャート（drawBlocksChart）。地図のとき・図の代わりに案内を出しているときは null
  let lastView = null;        // 直前の render() の視点（町丁目の比較に入ったときを見分ける）
  let pointBlockCache = { key: null, index: -1 };
  let blockIndexByKey = new Map();
  let layoutVersion = 0;   // layout() のたびに増える（道の線の座標を作り直す目印）
  let roadsKey = null;
  let listKey = null;
  let compareWidth = 0;
  let tooltipPinned = false;  // 施設の点をクリックして出した説明（ほかを重ねるまで残す）
  let places = [];            // 地名 [{kind: 'town'|'chome', name, pop, feature, el, x, y, box, shown, reason}]
  let placeSwitchK = Infinity;  // この倍率以上で町丁目名、未満で町名（layout() で決める）
  let placeMode = 'town';
  let placeUiRects = [];      // 地図の上に重なるボタンの、地図の中での矩形（layout() で測る）
  let placeMeasureEl = null;

  // ---------- 3. 要素と地図の入れ物 ----------

  const $ = (id) => document.getElementById(id);
  const mapEl = $('map');
  const svg = d3.select('#map-svg');
  const tooltip = $('tooltip');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const narrow = window.matchMedia('(max-width: 799px)');

  // 描く順（下から上）。gZoom の中が拡大・移動の対象
  const gZoom = svg.append('g').attr('id', 'zoom-root');
  // 人口 0 の町丁目の斜線（灰色の面に斜線。町丁目の比較の地図 .chome.is-nopop と、凡例の見本 .bl-sw.is-nopop が同じ見た目になるよう CSS で色を決める）
  const hatch = svg.append('defs').append('pattern').attr('id', 'hatch-nopop')
    .attr('width', 7).attr('height', 7).attr('patternUnits', 'userSpaceOnUse').attr('patternTransform', 'rotate(45)');
  hatch.append('rect').attr('class', 'hatch-bg').attr('width', 7).attr('height', 7);
  hatch.append('line').attr('class', 'hatch-line').attr('x1', 0).attr('y1', 0).attr('x2', 0).attr('y2', 7);
  const layers = {
    neighbors: gZoom.append('g').attr('id', 'layer-neighbors'),
    blocks: gZoom.append('g').attr('id', 'layer-blocks'),
    highlight: gZoom.append('g').attr('id', 'layer-highlight'),     // 町丁目の比較：カーソルを重ねた町丁目の縁
    roads: gZoom.append('g').attr('id', 'layer-roads'),             // 主観視点：歩いて届く道
    facilities: gZoom.append('g').attr('id', 'layer-facilities'),   // 俯瞰視点：施設の点
    subjective: gZoom.append('g').attr('id', 'layer-subjective'),   // 主観視点：円・届く施設の点
    places: gZoom.append('g').attr('id', 'layer-places'),           // 江東区の地名（町名または町丁目名）
    labels: gZoom.append('g').attr('id', 'layer-labels'),
    marker: gZoom.append('g').attr('id', 'layer-marker')
  };

  let W = 0, H = 0;
  let projection = d3.geoMercator();
  let path = d3.geoPath(projection);
  let transform = d3.zoomIdentity;
  let cameraKey = null;

  let blockSel = null, facilitySel = null, neighborLabelSel = null;
  let markerSel = null, highlightSel = null;

  // ---------- 4. データの読み込み ----------

  function loadJSON(url) {
    return fetch(url).then((r) => {
      if (!r.ok) throw new Error(url + ' (' + r.status + ')');
      return r.json();
    });
  }

  // 自治体を選ぶ：URL の ?city=<id>。指定がない・空・一覧にない id のときは、cities.json の既定の自治体
  function pickCityId(cities) {
    const ids = (cities.cities || []).map((c) => c.id);
    const asked = new URLSearchParams(window.location.search).get('city');
    if (asked && ids.indexOf(asked) >= 0) return asked;
    if (ids.indexOf(cities.default) >= 0) return cities.default;
    if (!ids.length) throw new Error(CITIES_URL + ' に自治体がありません');
    return ids[0];
  }

  // 手段ごとの値（travels の1項目 tr から）。walk は費用が距離（m。上限 = 分数 × mPerMin、円の半径も同じ）、
  // car は費用が所要時間（秒。上限 = 分数 × 60、円の半径 = 分数 × circleKmh）
  function travelParams(tr) {
    if (tr.mode !== 'walk' && tr.mode !== 'car') throw new Error('移動の手段 ' + tr.mode + ' には未対応です（city.json の travel.mode）');
    const car = tr.mode === 'car';
    const costPerMin = car ? 60 : tr.mPerMin;
    return {
      tr,
      speedMPerMin: car ? NaN : tr.mPerMin,
      costPerMin,
      circleMPerMin: car ? tr.circleKmh * 1000 / 60 : tr.mPerMin,
      text: {
        roads: tr.roads || '歩ける道',
        listOrder: tr.listOrder || '歩く分数の短い順',
        network: tr.network || '歩行者ネットワーク'
      },
      minutes: tr.minutes.slice(),
      gridMax: Math.max(...tr.minutes) * costPerMin,
      legend: [
        ['key-reached', tr.verb + '届く'], ['key-hollow', '円の中だが届かない'], ['key-road', tr.verb + '届く道'], ['key-circle', '直線距離の円']
      ]
    };
  }

  // いまの手段の値を、このファイルの設定（TRAVEL_MODE など）と WORDS.verb に入れる。起動時と、手段を変えたとき（setState）
  function applyTravel(mode) {
    const tp = TRAVEL_PARAMS.get(mode);
    CUR_TRAVEL = tp.tr;
    TRAVEL_MODE = tp.tr.mode;
    SPEED_M_PER_MIN = tp.speedMPerMin;
    COST_PER_MIN = tp.costPerMin;
    CIRCLE_M_PER_MIN = tp.circleMPerMin;
    TRAVEL_TEXT = tp.text;
    MINUTE_CHOICES = tp.minutes;
    GRID_MAX_M = tp.gridMax;
    LEGEND_ITEMS = tp.legend;
    WORDS.verb = tp.tr.verb;
  }

  // city.json の値から、このファイルの設定（上の let）と、ページの文言を決める。起動時に1回だけ。id は選んだ自治体の id（フォルダ data/<id>/ の名前）
  function applyCity(cfg, id, cities) {
    const words = cfg.words, pop = cfg.population;
    // 手段：travels があればその順（先頭が既定）、なければ travel の1つだけ
    TRAVELS = Array.isArray(cfg.travels) && cfg.travels.length ? cfg.travels.slice() : [cfg.travel];
    TRAVEL_PARAMS = new Map(TRAVELS.map((tr) => [tr.mode, travelParams(tr)]));
    if (pop.method !== 'blocks' && pop.method !== 'mesh') throw new Error('人口の置き方 ' + pop.method + ' には未対応です（city.json の population.method）');
    if (cfg.id !== id) console.warn('city.json の id（' + cfg.id + '）がフォルダの名前（' + id + '）と違います。フォルダの名前で読み込みます');
    city = cfg;
    URLS = {};
    MESH = pop.method === 'mesh';
    for (const key of ['facilities', 'blocks', 'ward', 'neighbors']) URLS[key] = dataUrl(id, key);
    // 道のネットワーク：車の手段があれば net.json（徒歩も同じ道を距離で数える）、徒歩だけなら walk.json
    URLS.net = dataUrl(id, TRAVELS.some((tr) => tr.mode === 'car') ? 'net' : 'walk');
    if (MESH) URLS.mesh = dataUrl(id, 'mesh');
    M_PER_DEG_LON = 111320 * Math.cos(cfg.lat0 * Math.PI / 180);
    LABEL_NEIGHBORS = new Set(cfg.neighborLabels || []);
    GRID_STEP_M = cfg.gridStepM;
    CITY_NOTES = Array.isArray(cfg.notes) ? cfg.notes.slice() : [];

    // 文言：words（resident、inside、whole、outside、border）と、手段の verb（applyTravel が入れる）から作る
    WORDS = Object.assign({}, words, {
      verb: '',
      insideAll: words.compare || (words.inside + '全体'),   // 「区内全体」（「区内全体との比較」「区内全体を計算中」）。神山町は words.compare の「町全体」
      insidePoints: words.inside + 'の地点'              // 「区内の地点」（面積基準の文の主語）
    });
    state.mode = TRAVELS[0].mode;
    applyTravel(state.mode);
    state.minutes = CUR_TRAVEL.defaultMinutes;
    SCOPE_NOTE = { ward: words.whole + 'の件数', reach: '届く施設の内訳' };
    AGE_CHOICES = pop.age === false ? ageChoices(words.resident).slice(0, 1) : ageChoices(words.resident);
    // メッシュ人口では基準は人口だけ（面積基準・年代の注記は作らない）。人口の注記の後半（道につながらない人数）は、計算のあとで足す（compareNoteText）
    COMPARE_NOTES = MESH ? { popAll: pop.note } : {
      popAll: pop.note,
      popAge: pop.noteAge || pop.note,
      area: words.inside + 'に ' + GRID_STEP_M + ' m 間隔で置いた地点。川や海の上を除く'
    };
    applyCityToDom(id, cities);
  }

  // 上段の見出し：自治体名をドロップダウン（#city-select）にして「［江東区 ▾］の公共施設　俯瞰と主観」の形にする。
  // 選ぶと、URL を ?city=<id> にしてページを読み込み直す（状態は初期値に戻る）。自治体が1つだけのときは、文字のまま
  function renderCityTitle(id, cities) {
    const h1 = document.querySelector('header.top h1');
    const list = (cities && cities.cities) || [];
    const title = city.title;
    if (list.length < 2 || title.indexOf(city.name) !== 0) {
      h1.textContent = title;
      return;
    }
    const sel = el('select');
    sel.id = 'city-select';
    sel.setAttribute('aria-label', '自治体');
    sel.autocomplete = 'off';         // 戻るで読み込み直したときに、ブラウザが前の選択を復元しないように
    for (const c of list) {
      const o = el('option', null, c.name);
      o.value = c.id;
      sel.appendChild(o);
    }
    sel.value = id;
    sel.addEventListener('change', () => {
      if (sel.value === id) return;
      const u = new URL(window.location.href);
      u.search = '?city=' + encodeURIComponent(sel.value);
      window.location.assign(u.toString());
    });
    // 「戻る」でページがそのまま戻ったとき（bfcache）は、離れる前に選んだ自治体が残っているので、表示中の自治体に戻す
    window.addEventListener('pageshow', () => { sel.value = id; });
    const pick = el('span', 'city-pick');
    pick.appendChild(sel);
    h1.replaceChildren(pick, title.slice(city.name.length));
  }

  // ページの中の、自治体ごとに違う文言（index.html は自治体によらない中立の文言を持ち、ここで置き換える）。
  // <title> は、どの自治体でも index.html の「公共施設　俯瞰と主観」のまま（renderHeader も同じ値を書く）
  function applyCityToDom(id, cities) {
    renderCityTitle(id, cities);
    $('map-svg').setAttribute('aria-label', city.name + 'の地図。町丁目と公共施設の位置を示します。');
    renderTravelBar();
    $('ptab-compare').textContent = WORDS.insideAll + 'との比較';
    $('subj-compare').setAttribute('aria-label', WORDS.insideAll + 'との比較');
    $('zoom-reset').setAttribute('aria-label', WORDS.whole + 'を表示');
    $('blocks-note-outside').textContent = WORDS.outside + 'の施設は数えていないので、' + WORDS.border + 'の町は実際より少なく出ます';
    $('btn-blocks').hidden = !(city.views && city.views.blocks);
    // 出典（地図の下の行）：「<label>：<a>名前</a><after>」。行と行のあいだの空白（index.html に書いていたときの改行）も同じように入れる
    const items = [];
    for (const src of city.sources) {
      const li = el('li');
      const a = el('a', null, src.name);
      a.href = src.url;
      a.target = '_blank';
      a.rel = 'noopener';
      li.append(src.label + '：', a, src.after || '');
      items.push(document.createTextNode('\n'), li);
    }
    items.push(document.createTextNode('\n'));
    $('source-list').replaceChildren(...items);
  }

  // 操作の帯の、手段の文言：分数のボタンの前のラベル（手段が1つのときだけ。2つ以上のときは手段の切り替えがラベルを兼ねる）、
  // 分数のボタンの aria-label、注記（note）と前提（caveat。車のときだけ）。起動時と、手段を変えたとき
  let barTravelMode = null;
  function renderTravelBar() {
    const tr = CUR_TRAVEL;
    if (barTravelMode === tr.mode) return;
    barTravelMode = tr.mode;
    $('subj-travel-label').textContent = tr.label;
    $('subj-travel-label').hidden = TRAVELS.length > 1;
    $('subj-minute-btns').setAttribute('aria-label', tr.label + 'の分数');
    // 注記：全角の「（」から後ろ（「（年代によらず同じ）」など）は、狭いときに別の行へ折り返せる別のまとまり（町丁目の比較では出さない）
    // 「（」の前は、読点「、」と句点「。」のあとでだけ折り返せる（長い注記が狭い幅で帯からはみ出さないように。江東区の注記には読点も句点もない）
    const note = tr.note || '';
    const cut = note.indexOf('（');
    const main = cut < 0 ? note : note.slice(0, cut), aside = cut < 0 ? '' : note.slice(cut);
    const hint = $('subj-travel-note');
    hint.replaceChildren(...main.split(/(?<=[、。])/).filter((part) => part).map((part) => el('span', 'nb', part)));
    if (aside) hint.appendChild(el('span', 'nb nb-age', aside));
    // 注記のあとに、物差しの前提（車：「車を運転できる人にとっての数です」）を、注記と同じ大きさで添える。
    // 注記と前提を2つのまとまりにして、間は少し空ける（折り返して行の頭に来たときは空けない）
    hint.classList.toggle('has-caveat', !!tr.caveat);
    if (tr.caveat) {
      const noteBox = el('span', 'note-main');
      noteBox.append(...hint.childNodes);
      hint.replaceChildren(noteBox, el('span', 'nb nb-caveat', tr.caveat));
    }
  }

  function load() {
    return Promise.all([
      loadJSON(URLS.facilities), loadJSON(URLS.blocks),
      loadJSON(URLS.ward), loadJSON(URLS.neighbors)
    ]).then(([facilities, blocks, ward, neighbors]) => {
      data.facilities = facilities;
      data.blocks = blocks;
      data.ward = ward;
      data.neighbors = neighbors;

      // 大区分：city.json の categories の順（書いていないものは、件数の多い順にそのあとへ）。categories がなければ件数の多い順
      const counts = d3.rollup(facilities, (v) => v.length, (d) => d.cat);
      const catRank = new Map((city.categories || []).map((n, i) => [n, i]));
      const rankOf = (name) => (catRank.has(name) ? catRank.get(name) : catRank.size);
      data.catList = Array.from(counts, ([name, count]) => ({ name, count }))
        .sort((a, b) => rankOf(a.name) - rankOf(b.name) || b.count - a.count);
      state.cats = new Set(data.catList.map((c) => c.name));

      // 用意する地点：lon・lat があればそれ、なければ同じ名前の町丁目の代表点（cx, cy）。どちらもなければ出さない
      const byName = new Map(blocks.features.map((f) => [f.properties.name, f.properties]));
      data.presets = city.presets
        .filter((p) => (isFinite(p.lon) && isFinite(p.lat)) || byName.has(p.name))
        .map((p) => (isFinite(p.lon) && isFinite(p.lat)
          ? { name: p.name, lon: p.lon, lat: p.lat }
          : { name: p.name, lon: byName.get(p.name).cx, lat: byName.get(p.name).cy }));
      blockIndexByKey = new Map(blocks.features.map((f, i) => [f.properties.key, i]));
      data.blockList = blocks.features.map((f) => ({
        name: f.properties.name, lon: f.properties.cx, lat: f.properties.cy, town: townOf(f.properties.name)
      }));
    });
  }

  // 読み込み後に1回だけ呼ぶ。最初の描画のあとで、歩行者ネットワークを読み込んで計算の下ごしらえをする。
  // 重い格子点の計算（gridReach、約0.9秒）は、「区内全体を計算中」を画面に出してから始める。
  function afterDataLoaded() {
    if (typeof KotoWalk === 'undefined') {
      walk.error = '計算モジュール（walk.js）を読み込めませんでした。';
      render();
      return;
    }
    Promise.all([loadJSON(URLS.net), MESH ? loadJSON(URLS.mesh) : null]).then(([json, mesh]) => {
      walk.netJson = json;
      buildGraph(state.mode);     // いまの手段のグラフ（ほかの手段のグラフは、最初に使ったときに作る）
      // 比較の地点：メッシュ人口ではメッシュの中心（重みはメッシュの人口）、それ以外は区域の中に gridStepM 間隔で置いた格子点
      walk.grid = MESH ? KotoWalk.gridFromMesh(mesh, data.blocks) : KotoWalk.buildGrid(data.blocks, GRID_STEP_M, { refLat: city.lat0 });
      ensureGrid(state.mode);     // 「区内全体を計算中」にして、画面に描いたあとで重い計算を始める
      render();                   // 地点の計算はすぐ使える。比較の欄は「区内全体を計算中」
    }).catch((err) => {
      walk.error = TRAVEL_TEXT.network + 'を読み込めませんでした（' + err.message + '）。';
      console.error(err);
      render();
    });
  }

  // 手段 mode のグラフと施設の結びつけを作る（作ってあれば何もしない）。道のネットワークを読み込む前は何もしない
  function buildGraph(mode) {
    const rec = travelRec(mode);
    if (rec.graph || !walk.netJson) return rec;
    const t0 = performance.now();
    rec.graph = KotoWalk.createGraph(walk.netJson, graphOptions(TRAVEL_PARAMS.get(mode).tr));
    rec.snap = KotoWalk.snapFacilities(rec.graph, data.facilities);
    rec.graphMs = performance.now() - t0;
    // すべての手段のグラフを作ったら、読み込んだ道のデータは要らない
    if (TRAVELS.every((tr) => travelRec(tr.mode).graph)) walk.netJson = null;
    return rec;
  }

  // 最初に使ったときに作る（失敗したら、読み込みの失敗と同じ案内を出す）。作れたとき（作ってあったとき）は true
  function ensureGraph(mode) {
    const rec = travelRec(mode);
    if (rec.graph) return true;
    if (!walk.netJson || walk.error) return false;
    try {
      buildGraph(mode);
    } catch (err) {
      walk.error = TRAVEL_PARAMS.get(mode).text.network + 'を読み込めませんでした（' + err.message + '）。';
      console.error(err);
      return false;
    }
    return true;
  }

  // 手段 mode の、区内全体との比較の計算（gridReach、上限はその手段の最大の分数）。まだなら「計算中」にして、画面に描いたあとで始める
  function ensureGrid(mode) {
    const rec = travelRec(mode);
    if (rec.gridStatus !== 'idle' || !rec.graph || !walk.grid) return;
    rec.gridStatus = 'computing';
    requestAnimationFrame(() => setTimeout(() => {
      try {
        const t0 = performance.now();
        rec.gridReach = KotoWalk.gridReach(rec.graph, rec.snap, walk.grid, TRAVEL_PARAMS.get(mode).gridMax);
        rec.gridMs = performance.now() - t0;
        // 道に結びつけられない地点の人口（ok = 0 の点の grid.weight の合計）。メッシュ人口の注記「道につながらない N 人を除く」に使う
        let un = 0;
        for (let i = 0; i < rec.gridReach.ok.length; i++) if (!rec.gridReach.ok[i]) un += walk.grid.weight[i];
        rec.unlinkedPop = un;
        rec.gridStatus = 'ready';
      } catch (err) {
        rec.gridStatus = 'error';
        console.error(err);
      }
      render();
    }, 30));
  }

  // createGraph に渡す値：距離の換算の緯度と、車のときは直線部分の速さ（m/秒）と結びつけの上限（notes/data-contract.md「実装で決めたこと」）。
  // 徒歩は cost: 'meters'（車の道のネットワーク net.json でも、辺の所要時間 t を使わず距離で数える。walk.json には t がないので結果は同じ）
  function graphOptions(tr) {
    const o = { refLat: city.lat0 };
    if (tr.mode === 'car') o.accessMPerSec = tr.accessKmh / 3.6;
    else o.cost = 'meters';
    if (tr.snapMaxM != null) o.snapMaxM = tr.snapMaxM;
    return o;
  }

  // ---------- 5. 地図 ----------

  const zoom = d3.zoom()
    .scaleExtent([1, 80])
    .clickDistance(CLICK_DISTANCE)
    .on('zoom', (event) => {
      transform = event.transform;
      applyTransform();
    });

  svg.call(zoom).on('dblclick.zoom', null);

  // 施設の点のホバー（強調とツールチップ）とクリック（説明を出す。地点は動かさない）
  function bindFacilityDot(sel, infoFor) {
    sel
      .on('pointerenter', function (event, d) {
        d3.select(this).classed('is-hover', true);
        const info = infoFor(d, false);
        showTooltip(event, info.title, info.sub);
      })
      .on('pointermove', (event) => moveTooltip(event))
      .on('pointerleave', function () {
        d3.select(this).classed('is-hover', false);
        if (!tooltipPinned) hideTooltip();
      })
      .on('click', function (event, d) {
        event.stopPropagation();          // 地図のクリック（地点の選択）にはしない
        const info = infoFor(d, true);
        showTooltip(event, info.title, info.sub, true);
      });
  }

  function buildMap() {
    layers.neighbors.selectAll('path').data(data.neighbors.features).join('path')
      .attr('class', 'neighbor');

    blockSel = layers.blocks.selectAll('path').data(data.blocks.features).join('path')
      .attr('class', 'chome')
      .on('pointerenter', function (event, d) {
        d3.select(this).classed('is-hover', true);
        if (state.view === 'blocks') {
          // 町丁目の比較：町丁目名・中央値（最小〜最大）・人口。一覧の同じ町丁目の行も強調する
          const idx = blockIndexByKey.get(d.properties.key);
          const t = blockTooltipText(idx);
          showTooltip(event, d.properties.name, t);
          highlightBlock(idx);          // 一覧の同じ行を強調するだけで、一覧はスクロールしない
        } else {
          showTooltip(event, d.properties.name, '人口 ' + fmt(d.properties.pop) + ' 人');
        }
      })
      .on('pointermove', (event) => moveTooltip(event))
      .on('pointerleave', function () {
        d3.select(this).classed('is-hover', false);
        if (!tooltipPinned) hideTooltip();
        if (state.view === 'blocks') highlightBlock(null);
      });

    highlightSel = layers.highlight.append('path').attr('class', 'block-highlight').attr('display', 'none');

    // 区の外形（ward）の線は描かない（海の上まで広がるため）。ward は投影の範囲決めにだけ使う

    facilitySel = layers.facilities.selectAll('circle').data(data.facilities, (d) => d.id).join('circle')
      .attr('class', 'facility');
    bindFacilityDot(facilitySel, (d, full) => ({
      title: d.name,
      sub: d.sub + '（' + d.cat + '）' + (full ? '\n' + d.addr : '')
    }));

    const labelData = data.neighbors.features.filter((f) => LABEL_NEIGHBORS.has(f.properties.name));
    neighborLabelSel = layers.labels.selectAll('text').data(labelData).join('text')
      .attr('class', 'neighbor-label')
      .text((d) => d.properties.name);

    buildPlaces();

    markerSel = layers.marker.append('g').attr('class', 'marker').attr('display', 'none');
    markerSel.append('circle').attr('class', 'marker-ring').attr('r', 9);
    markerSel.append('circle').attr('class', 'marker-dot').attr('r', 3.5);
    markerSel.append('text').attr('class', 'marker-label').attr('y', 6).text(POINT_FALLBACK_LABEL);
  }

  // 地名：町名 45 と町丁目名 155 の text を1回だけ作る。位置は drawGeometry()、出すかどうかは updatePlaceLabels()
  function buildPlaces() {
    const polygonsOf = (f) => (f.geometry.type === 'Polygon' ? [f.geometry.coordinates] : f.geometry.coordinates);
    const items = [];
    // 町名：同じ町名の町丁目をまとめた面（MultiPolygon）。人口は町丁目の合計
    for (const [name, feats] of d3.group(data.blocks.features, (f) => townOf(f.properties.name))) {
      items.push({
        kind: 'town', name,
        pop: d3.sum(feats, (f) => f.properties.pop),
        feature: { type: 'Feature', properties: { name }, geometry: { type: 'MultiPolygon', coordinates: feats.flatMap(polygonsOf) } }
      });
    }
    for (const f of data.blocks.features) {
      items.push({ kind: 'chome', name: f.properties.name, pop: f.properties.pop, feature: f });
    }
    items.forEach((it, i) => { it.idx = i; it.x = 0; it.y = 0; it.fits = false; it.reason = ''; it.shown = null; });
    places = items;

    // 文字の大きさの測定用（画面上 14px の、見えない text）。外接矩形は、text-anchor: middle の基点からの差で持つ
    placeMeasureEl = svg.append('text').attr('class', 'place-label place-measure').attr('aria-hidden', 'true')
      .attr('x', 0).attr('y', 0).attr('font-size', PLACE_FONT_PX).attr('stroke-width', 0).node();

    const g = layers.places;
    g.selectAll('text').data(places).join('text')
      .attr('class', (d) => 'place-label place-' + d.kind)
      .attr('data-name', (d) => d.name)
      .attr('display', 'none')
      .text((d) => d.name)
      .each(function (d) {
        d.el = this;
        placeMeasureEl.textContent = d.name;
        const b = placeMeasureEl.getBBox();
        const pad = PLACE_PAD_PX + PLACE_HALO_PX / 2;     // 余白と、縁取りのはみ出し
        d.box = { x0: b.x - pad, y0: b.y - pad, x1: b.x + b.width + pad, y1: b.y + b.height + pad, w: b.width, h: b.height };
      });
  }

  const boxesIntersect = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;

  // 地名のどれを出すか。倍率が placeSwitchK 以上なら町丁目名、未満なら町名の中から、
  // 人口の多いものから順に、画面上の外接矩形が、すでに出すものと交差せず、地図の中に収まるものだけを選ぶ。
  //   すでに出すもの = 周辺の区名、地点のラベル、地図の左上のボタン、先に選んだ地名
  // 拡大・移動のたびに（applyTransform から）、描画のたびに（render から）判定し直す
  function updatePlaceLabels() {
    if (!places.length || !W) return;
    const k = transform.k;
    placeMode = k >= placeSwitchK ? 'chome' : 'town';
    layers.places.attr('data-mode', placeMode);

    const mr = mapEl.getBoundingClientRect();
    const fixed = placeUiRects.slice();
    if (neighborLabelSel) {
      neighborLabelSel.each(function () {
        if (this.getAttribute('display') === 'none') return;
        const r = this.getBoundingClientRect();
        fixed.push({ x0: r.left - mr.left - 2, y0: r.top - mr.top - 2, x1: r.right - mr.left + 2, y1: r.bottom - mr.top + 2 });
      });
    }
    if (state.point && markerSel) {
      const p = projection([state.point.lon, state.point.lat]);
      const mx = transform.applyX(p[0]), my = transform.applyY(p[1]);
      const lb = markerSel.select('.marker-label').node().getBBox();    // 印の座標系（1 単位 = 画面上 1px）
      const pad = 4;                                                    // 縁取り（4px）のはみ出し
      fixed.push({ x0: mx + lb.x - pad, y0: my + lb.y - pad, x1: mx + lb.x + lb.width + pad, y1: my + lb.y + lb.height + pad });
    }

    const accepted = fixed.slice();
    const cands = places.filter((pl) => pl.kind === placeMode)
      .sort((a, b) => b.pop - a.pop || a.idx - b.idx);
    for (const pl of places) { pl.fits = false; pl.reason = pl.kind === placeMode ? '' : 'other-scale'; }
    // 選んだ地点のラベルが町丁目名なので、同じ名前の地名は重ねて出さない
    const pointName = state.point ? pointLabel(state.point) : null;
    for (const pl of cands) {
      if (pl.kind === 'chome' && pl.name === pointName) { pl.reason = 'same-as-point'; continue; }
      const sx = transform.applyX(pl.x), sy = transform.applyY(pl.y);
      const r = { x0: sx + pl.box.x0, y0: sy + pl.box.y0, x1: sx + pl.box.x1, y1: sy + pl.box.y1 };
      if (r.x1 <= 0 || r.y1 <= 0 || r.x0 >= W || r.y0 >= H) { pl.reason = 'outside'; continue; }          // 画面の外
      if (!(r.x0 >= 0 && r.y0 >= 0 && r.x1 <= W && r.y1 <= H)) { pl.reason = 'edge'; continue; }        // 地図の端で切れる
      if (accepted.some((a) => boxesIntersect(a, r))) { pl.reason = 'overlap'; continue; }
      accepted.push(r);
      pl.fits = true;
      pl.reason = 'shown';
    }
    for (const pl of places) {
      const show = state.labels && pl.fits;
      if (pl.shown !== show) {
        pl.shown = show;
        if (show) pl.el.removeAttribute('display'); else pl.el.setAttribute('display', 'none');
      }
    }
  }

  // 地名の状況（確認スクリプト用）：いまの倍率で出す種類（町名 | 町丁目名）の、出す名前・重なりで出さない名前・
  // 地図の端で切れるので出さない名前・画面の外の名前
  function placeStats() {
    const cur = places.filter((pl) => pl.kind === placeMode);
    const names = (reason) => cur.filter((pl) => pl.reason === reason).map((pl) => pl.name);
    return {
      mode: placeMode, k: transform.k, switchK: placeSwitchK, total: cur.length, on: state.labels,
      shown: names('shown'), overlap: names('overlap'), edge: names('edge'), outside: names('outside')
    };
  }

  // 画面の大きさに合わせて投影を決める
  function layout() {
    const rect = mapEl.getBoundingClientRect();
    W = Math.max(1, Math.round(rect.width));
    H = Math.max(1, Math.round(rect.height));
    svg.attr('viewBox', '0 0 ' + W + ' ' + H);

    const pad = Math.min(W, H) < 500 ? 14 : 30;
    projection = d3.geoMercator().fitExtent([[pad, pad], [W - pad, H - pad]], data.ward);
    path = d3.geoPath(projection);
    layoutVersion++;

    zoom.extent([[0, 0], [W, H]])
      .translateExtent([[-W * 0.25, -H * 0.25], [W * 1.25, H * 1.25]]);

    // 地名を町名から町丁目名に切り替える倍率：主観視点で、選べる最大の分数（江東区は 15 分）の円が収まる表示（cameraTarget と同じ式）の倍率の 0.9 倍。
    // 円の半径の画面上の長さ（メルカトルの x）は緯度によらないので、区の中心で測った値がどの地点でも同じになる。
    // 地図の大きさが変わるたびに（layout）決め直すので、画面の大きさによらず「15分の円が収まる表示 = 町丁目名」になる
    // 手段が2つ以上あるときは、先頭（既定）の手段の円で決める（手段を変えても、地名の切り替わる倍率は変えない）
    const c = d3.geoCentroid(data.ward);
    const tp0 = TRAVEL_PARAMS.get(TRAVELS[0].mode);
    placeSwitchK = PLACE_SWITCH_MARGIN * fitK(c[0], c[1], Math.max(...tp0.minutes) * tp0.circleMPerMin);
    measureUiRects();
  }

  // 地図の上に重なるボタン（左上の「＋」「－」など）の矩形。地名がボタンの下に隠れないようにする
  function measureUiRects() {
    const m = mapEl.getBoundingClientRect();
    // 主観視点の凡例（地図の左下に重ねているとき）も、地名が下に隠れないよう数える。地図の下に置いているときは、地図の外なので数えない
    const boxes = Array.from(mapEl.querySelectorAll('.zoom-ctl button, .subj-legend:not([hidden])'));
    placeUiRects = boxes.map((b) => {
      const r = b.getBoundingClientRect();
      return { x0: r.left - m.left - 4, y0: r.top - m.top - 4, x1: r.right - m.left + 4, y1: r.bottom - m.top + 4 };
    });
  }

  function drawGeometry() {
    layers.neighbors.selectAll('path').attr('d', path);
    blockSel.attr('d', path);
    if (highlightSel) highlightSel.attr('display', 'none');     // 縁の形は投影に依存するので、作り直すまで消す

    facilitySel.each(function (d) {
      const p = projection([d.lon, d.lat]);
      this.setAttribute('cx', p[0].toFixed(2));
      this.setAttribute('cy', p[1].toFixed(2));
    });

    // 周辺の区の名前：画面の中に代表点があるものだけ
    neighborLabelSel.each(function (d) {
      const c = path.centroid(d);
      const inside = isFinite(c[0]) && c[0] > 40 && c[0] < W - 40 && c[1] > 24 && c[1] < H - 24;
      this.setAttribute('display', inside ? null : 'none');
      this.setAttribute('x', c[0]);
      this.setAttribute('y', c[1]);
    });

    // 地名の位置：町名は同じ町名の町丁目をまとめた面の重心、町丁目名は各町丁目の重心（どちらも画面の座標）
    for (const pl of places) {
      const c = path.centroid(pl.feature);
      pl.x = c[0];
      pl.y = c[1];
      pl.el.setAttribute('x', c[0].toFixed(2));
      pl.el.setAttribute('y', c[1].toFixed(2));
    }

    applyTransform();
  }

  // 拡大率が変わっても、点・文字・印の画面上の大きさを保つ
  function applyTransform() {
    const k = transform.k;
    gZoom.attr('transform', transform.toString());

    const r = (Math.min(9, 3.4 * Math.pow(k, 0.3)) / k).toFixed(4);
    if (facilitySel) facilitySel.attr('r', r);
    layers.subjective.selectAll('circle.subj-dot').attr('r', r);
    if (neighborLabelSel) neighborLabelSel.attr('font-size', (13 / k).toFixed(4));
    layers.places.selectAll('text')
      .attr('font-size', (PLACE_FONT_PX / k).toFixed(5))
      .attr('stroke-width', (PLACE_HALO_PX / k).toFixed(5));

    placeMarker();
    updatePlaceLabels();
  }

  function placeMarker() {
    if (!markerSel || !state.point) return;
    const p = projection([state.point.lon, state.point.lat]);
    const k = transform.k;
    markerSel.attr('transform', 'translate(' + p[0] + ',' + p[1] + ') scale(' + (1 / k).toFixed(5) + ')');
    // 右端に近いときは、ラベルを印の左側に出す
    const screenX = transform.applyX(p[0]);
    const flip = screenX > W - 130;
    markerSel.select('.marker-label')
      .attr('x', flip ? -16 : 16)
      .attr('text-anchor', flip ? 'end' : 'start');
  }

  // カメラ：俯瞰は区全体、主観は選んだ地点を中心に、円（半径 = 分数 × 80 m）が収まる倍率
  // 点 (lon, lat) を中心に、半径 radiusM の円が収まる倍率（1 以上 60 以下）
  function fitK(lon, lat, radiusM) {
    const c = projection([lon, lat]);
    const e = projection([lon + radiusM / M_PER_DEG_LON, lat]);
    const rPx = Math.abs(e[0] - c[0]);
    return Math.max(1, Math.min(60, FIT_RATIO * Math.min(W, H) / rPx));
  }

  function cameraTarget() {
    if (state.view === 'subjective' && state.point) {
      const radiusM = circleRadiusM(state.minutes);
      const c = projection([state.point.lon, state.point.lat]);
      const k = fitK(state.point.lon, state.point.lat, radiusM);
      return d3.zoomIdentity.translate(W / 2 - c[0] * k, H / 2 - c[1] * k).scale(k);
    }
    return d3.zoomIdentity;
  }

  function applyCamera(animate) {
    const t = cameraTarget();
    if (animate && !reducedMotion.matches) {
      svg.transition().duration(ANIM_MS).ease(d3.easeCubicInOut).call(zoom.transform, t);
    } else {
      svg.interrupt().call(zoom.transform, t);
    }
  }

  function currentCameraKey() {
    if (state.view === 'overview') return 'overview';
    if (state.view === 'blocks') return 'blocks';          // カメラは区全体（俯瞰と同じ）。視点が変わったら区全体に戻す
    if (!state.point) return 'subjective-none';
    return ['subjective', state.mode, state.point.lon, state.point.lat, state.minutes].join('|');
  }

  // ツールチップ（pin = true は、施設の点をクリックして出した説明。ほかを重ねるまで残す）
  function showTooltip(event, title, sub, pin) {
    tooltipPinned = !!pin;
    tooltip.innerHTML = '';
    const s = document.createElement('strong');
    s.textContent = title;
    tooltip.appendChild(s);
    if (sub) {
      const u = document.createElement('span');
      u.className = 't-sub';
      u.textContent = sub;      // 改行（\n）はそのまま複数行で出る
      tooltip.appendChild(u);
    }
    tooltip.hidden = false;
    placeTooltip(event);
  }

  function placeTooltip(event) {
    const [x, y] = d3.pointer(event, mapEl);
    const w = tooltip.offsetWidth, h = tooltip.offsetHeight;
    let left = x + 14, top = y + 16;
    if (left + w > W - 6) left = x - w - 14;
    if (top + h > H - 6) top = y - h - 12;
    tooltip.style.left = Math.max(4, left) + 'px';
    tooltip.style.top = Math.max(4, top) + 'px';
  }

  function moveTooltip(event) {
    if (!tooltipPinned) placeTooltip(event);
  }

  function hideTooltip() {
    tooltipPinned = false;
    tooltip.hidden = true;
  }

  // 重ねたときの強調表示とツールチップを消す（再描画のあと、地図のクリックのあと）
  function clearHover() {
    hideTooltip();
    svg.selectAll('.is-hover').classed('is-hover', false);
    highlightBlock(null);
  }

  // ---------- 6. 描画 ----------

  function setState(patch) {
    if (patch.view === 'blocks' && state.view !== 'blocks') state.blocksFrom = state.view;   // 入る前の視点を覚える
    // 手段を変える：その手段の文言と物差しに入れ替える。分数は、その手段に同じ分数があれば保ち、なければその手段の既定にする
    if (patch.mode !== undefined && patch.mode !== state.mode) {
      if (!TRAVEL_PARAMS.has(patch.mode)) return;
      applyTravel(patch.mode);
      const want = patch.minutes !== undefined ? patch.minutes : state.minutes;
      if (MINUTE_CHOICES.indexOf(want) < 0) patch = Object.assign({}, patch, { minutes: CUR_TRAVEL.defaultMinutes });
      buildMinuteButtons();
    }
    Object.assign(state, patch);
    render();
  }

  function render() {
    if (!loaded) return;
    clearHover();
    // いまの手段のグラフと比較の計算は、最初に使ったときに作る（作ってあれば何もしない）
    ensureGraph(state.mode);
    ensureGrid(state.mode);
    renderHeader();
    // 地図の場所の大きさは、操作の帯と凡例の出入り（凡例はチャートのとき図の下）で変わる。大きさを測る前に、それらを決めておく
    const chartOn = state.view === 'blocks' && state.blockDisplay === 'chart';
    mapEl.classList.toggle('is-chart', chartOn);
    if (state.view !== 'blocks') leaveBlocksView();
    else prepareBlocksLegend();
    prepareSubjLegend();     // 主観視点の凡例（地図の左下。幅 800px 未満は地図の下）。地図の場所の大きさを測る前に
    placeFilter();
    syncLayout();            // 操作の帯の出入りで地図の大きさが変わったら、投影を作り直す
    if (!chartOn) measureUiRects();      // チャートのあいだは地図のボタンが隠れて大きさが 0 なので、地図に戻ったときに測り直す
    renderFilter();
    renderCamera();
    const entering = state.view === 'blocks' && lastView !== 'blocks';
    if (state.view === 'overview') {
      renderOverviewMap();
      renderOverviewPanel();
    } else if (state.view === 'blocks') {
      renderBlocksMap();
      renderBlocksPanel(entering);
      renderBlocksDisplay();
    } else {
      renderSubjectiveMap();
      renderSubjectivePanel();
    }
    renderCityNotes();
    lastView = state.view;
    updatePlaceLabels();     // 地名：表示・非表示、地点の移動（地点のラベルとの重なり）
  }

  // 地図の大きさが変わっていたら、投影と描画を作り直す（カメラは動かさない）。変えたとき true
  function syncLayout() {
    const rect = mapEl.getBoundingClientRect();
    if (Math.round(rect.width) === W && Math.round(rect.height) === H) return false;
    layout();
    drawGeometry();
    return true;
  }

  function isVisible(d) { return state.cats.has(d.cat); }

  function visibleCount() {
    let n = 0;
    for (const d of data.facilities) if (isVisible(d)) n++;
    return n;
  }

  // 絞り込み後の施設を 1、それ以外を 0 にした配列（添字は facilities の添字）
  function getFacilityMask() {
    const mask = new Uint8Array(data.facilities.length);
    data.facilities.forEach((d, i) => { if (isVisible(d)) mask[i] = 1; });
    return mask;
  }

  function renderHeader() {
    const subj = state.view === 'subjective';
    const bar = subj || state.view === 'blocks';       // 操作の帯：主観視点は地点と分数、町丁目の比較は分数だけ（CSS が body[data-view] で出し分ける）
    document.body.dataset.view = state.view;
    document.querySelectorAll('.switch button, .aux-view').forEach((b) => {     // 切り替えの2つと、右端の「町丁目の比較」：表示中の視点のボタンだけ押された状態
      b.setAttribute('aria-pressed', String(b.dataset.view === state.view));
    });
    const q = QUESTIONS[state.view];
    $('question-who').textContent = q.who;
    $('question-text').textContent = q.text;
    $('question-gloss').textContent = q.gloss || '';
    $('question-gloss').hidden = !q.gloss;
    document.title = '公共施設　俯瞰と主観';

    $('subj-bar').hidden = !bar;
    $('map-guide').hidden = !(subj && !state.point);

    // 地図の左上のボタン：俯瞰は「全体」、主観は「地点」
    const reset = $('zoom-reset');
    reset.textContent = subj ? '地点' : '全体';
    reset.setAttribute('aria-label', subj ? '選んだ地点と円が収まる表示に戻す' : WORDS.whole + 'を表示');
    reset.disabled = subj && !state.point;

    // 手段の切り替え（travels が2つ以上のとき。主観視点の操作の帯の、分数の前）と、手段の文言
    renderTravelBar();
    if (TRAVELS.length > 1) {
      d3.select('#subj-mode-btns').selectAll('button').attr('aria-pressed', (d) => String(d.mode === state.mode));
    }

    $('labels-toggle').setAttribute('aria-pressed', String(state.labels));
    $('blocks-mode-map').setAttribute('aria-pressed', String(state.blockDisplay === 'map'));
    $('blocks-mode-chart').setAttribute('aria-pressed', String(state.blockDisplay === 'chart'));
  }

  // 大区分のボタンに出す件数。
  //   俯瞰視点、または主観視点で地点が未選択（地図に全施設を出している）のとき：区全体の件数
  //   主観視点で地点が選ばれているとき：その地点から歩いて届く施設の内訳
  //     （絞り込みの選択にかかわらず数える。選んでいる大区分の件数を足すと、見出しの数字になる）
  function catCounts() {
    //   has(i) は、施設 i（facilities の添字）がその範囲に入るか。ボタンの件数と小区分の件数は、どちらもこれで数える
    const s = state.view === 'subjective' ? computeSubjective() : null;
    if (!s) return { scope: 'ward', get: (d) => d.count, has: () => true };
    const by = new Map();
    if (s.meters) {
      data.facilities.forEach((f, i) => {
        if (isFinite(s.meters[i])) by.set(f.cat, (by.get(f.cat) || 0) + 1);
      });
    }
    return { scope: 'reach', get: (d) => by.get(d.name) || 0, has: (i) => !!s.meters && isFinite(s.meters[i]) };
  }

  // 大区分に含まれる小区分と件数（件数の多い順。同数は facilities.json に出てくる順）。範囲は catCounts() と同じ
  function subCounts(catName, c) {
    const by = new Map();
    data.facilities.forEach((f, i) => {
      if (f.cat === catName && c.has(i)) by.set(f.sub, (by.get(f.sub) || 0) + 1);
    });
    return Array.from(by, ([sub, n]) => ({ sub, n })).sort((a, b) => b.n - a.n);
  }

  function renderFilter() {
    const c = catCounts();
    const btn = d3.select('#filter-list').selectAll('button.cat')
      .attr('aria-pressed', (d) => String(state.cats.has(d.name)))
      .classed('is-zero', (d) => c.scope === 'reach' && c.get(d) === 0);
    btn.select('.count')
      .text((d) => fmt(c.get(d)))
      .attr('aria-label', (d) => c.get(d) + '件');
    // 件数が何の数かを見出しに添える（主観視点のみ）
    $('filter-note').textContent = state.view === 'overview' ? ''
      : '（' + SCOPE_NOTE[c.scope === 'reach' ? 'reach' : 'ward'] + '）';
    refreshPop();            // ヒントを出している最中に範囲が変わったら、中身を作り直す
  }

  // --- ヒント（#pop）：大区分のボタンの小区分と件数、一覧で省略された名前の全体 ---
  //   カーソルを重ねたとき、キーボードでフォーカスしたとき（:focus-visible）に出す。Esc、ボタンから離れる、スクロール（位置が変わったとき）で消す。
  //   ボタンや一覧の外側（パネルの左の地図の上）または名前の上に重ねて出すので、position: fixed で置く
  const popEl = $('pop');
  let popOwner = null;       // {kind: 'cat', el, name} | {kind: 'name', el}
  let popSig = '';           // ヒントを出したときのスクロール位置（位置が変わったときだけ消す）
  const scrollSig = () => {
    const ul = document.querySelector('.reach-list');
    return [window.scrollX, window.scrollY, $('panel').scrollTop, ul ? ul.scrollTop : 0].join('|');
  };

  function popContent() {
    if (!popOwner) return;
    popEl.replaceChildren();
    popEl.className = 'pop pop-' + popOwner.kind;
    if (popOwner.kind === 'name') {
      popEl.textContent = popOwner.el.textContent;
      return;
    }
    const c = catCounts();
    const rows = subCounts(popOwner.name, c);
    const total = d3.sum(rows, (r) => r.n);
    const head = el('div', 'pop-head');
    head.append(el('strong', null, popOwner.name), ' ', el('span', 'pop-total', fmt(total) + ' 施設'));
    popEl.appendChild(head);
    if (rows.length) {
      const ul = el('ul', 'pop-rows');
      for (const r of rows) {
        const li = el('li');
        li.append(el('span', 'pop-sub', r.sub), ' ', el('span', 'pop-n', fmt(r.n)));
        ul.appendChild(li);
      }
      popEl.appendChild(ul);
    } else {
      popEl.appendChild(el('p', 'pop-none', '届く施設はありません'));
    }
    popEl.appendChild(el('p', 'pop-scope', SCOPE_NOTE[c.scope]));
  }

  function popPlace() {
    if (!popOwner) return;
    const a = popOwner.el.getBoundingClientRect();
    const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
    const m = 8;
    popEl.style.left = '0px';
    popEl.style.top = '0px';
    popEl.style.maxWidth = popOwner.kind === 'name' ? Math.min(640, vw - 2 * m) + 'px' : '';
    const w = popEl.offsetWidth, h = popEl.offsetHeight;
    let left, top;
    if (popOwner.kind === 'name') {                 // 省略された名前の上に重ねて、全体を出す
      left = a.left - 10;
      top = a.top + a.height / 2 - h / 2;
    } else if (!narrow.matches) {                    // 横長の画面：パネルの左（地図の上）に、ボタンと同じ高さで
      left = $('panel').getBoundingClientRect().left - m - w;
      top = a.top + a.height / 2 - h / 2;
    } else {                                         // 縦に積む画面：ボタンのすぐ下（入らなければ上）
      left = a.left;
      top = a.bottom + 6;
      if (top + h > vh - m) top = a.top - h - 6;
    }
    popEl.style.left = Math.round(Math.max(m, Math.min(left, vw - w - m))) + 'px';
    popEl.style.top = Math.round(Math.max(m, Math.min(top, vh - h - m))) + 'px';
  }

  function showPop(owner) {
    hidePop();
    popOwner = owner;
    popContent();
    popEl.hidden = false;
    popPlace();
    popSig = scrollSig();
    if (owner.kind === 'cat') owner.el.setAttribute('aria-describedby', 'pop');
  }

  function hidePop() {
    if (popOwner && popOwner.kind === 'cat') popOwner.el.removeAttribute('aria-describedby');
    popOwner = null;
    popEl.hidden = true;
    popEl.replaceChildren();
  }

  function refreshPop() {
    if (!popOwner) return;
    if (popOwner.kind === 'name') { hidePop(); return; }     // 一覧を作り直したときは消す
    popContent();
    popPlace();
  }

  // 視点・地点・分数が変わったときだけカメラを動かす（絞り込みでは動かさない）
  function renderCamera() {
    const key = currentCameraKey();
    if (key !== cameraKey) {
      const first = cameraKey === null;
      cameraKey = key;
      applyCamera(!first);
    }
  }

  // 見出しの数字（俯瞰・主観で同じ要素）
  function showHeadline(lead, num, sub) {
    $('headline-lead').hidden = false;
    $('headline-lead').textContent = lead;
    $('headline-figure').hidden = false;
    $('headline-num').textContent = num;
    $('headline-sub').textContent = sub || '';
    $('headline-msg').hidden = true;
  }

  // 数字の代わりに案内・警告を出す（地点が未選択、道がない、読み込み中、失敗）
  function showHeadlineMessage(text, cls) {
    $('headline-lead').hidden = true;
    $('headline-figure').hidden = true;
    $('headline-sub').textContent = '';
    const m = $('headline-msg');
    m.hidden = false;
    m.className = 'subj-message' + (cls ? ' ' + cls : '');
    m.textContent = text;
  }

  // --- 俯瞰視点 ---

  function renderOverviewMap() {
    layers.facilities.attr('display', null);
    layers.roads.attr('display', 'none');
    layers.subjective.attr('display', 'none');
    layers.subjective.selectAll('*').remove();
    layers.roads.selectAll('*').remove();
    roadsKey = null;
    facilitySel.classed('is-dim', false).attr('display', (d) => (isVisible(d) ? null : 'none'));
    renderMarker();
  }

  function renderOverviewPanel() {
    showHeadline('表示している施設', fmt(visibleCount()),
      '全 ' + fmt(data.facilities.length) + ' 件のうち、選んだ大区分の施設');
    hideSubjectiveParts();
    listKey = null;
    $('sec-note').hidden = false;
    $('overview-note').textContent = state.point
      ? '印は、選んだ地点です。主観視点（2）で、ここから' + WORDS.verb + '届く施設を見られます。'
      : '地図をクリックすると、その地点を選んで主観視点に切り替えます。';
  }

  // --- 主観視点 ---

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };

  // 地点と分数ごとの計算。絞り込みでは変わらないので、手段・地点・分数が変わったときだけ計算し直す（1ミリ秒未満）。
  // mode を省くと、いまの手段。withSegs が false のときは届く道の線を作らない（もう一方の手段の数を数えるだけのとき）。
  // 返す値：{key, mode, point, minutes, maxM, radiusM, loc, noRoad, straight, meters, segs}
  //   loc         = graph.locate の結果（地点の候補ノードと直線距離。候補がないとき noRoad）
  //   straight[i] = 地点から施設 i までの直線距離（m）
  //   meters[i]   = 施設 i までの費用（徒歩は m、車は秒）。届かないとき Infinity（地点の近くに道がないときは null）
  //   segs        = 届く道の線分 [lon1, lat1, lon2, lat2, ...]（null のことがある。withSegs が false で作ったときは undefined）
  function computeSubjective(mode, withSegs) {
    mode = mode || state.mode;
    if (withSegs === undefined) withSegs = true;
    const p = state.point;
    if (!p || !TRAVEL_PARAMS.has(mode) || !ensureGraph(mode)) return null;
    const rec = travelRec(mode), tp = TRAVEL_PARAMS.get(mode);
    const key = mode + '|' + p.lon + '|' + p.lat + '|' + state.minutes;
    const cached = subjCaches.get(mode);
    if (cached && cached.key === key && (!withSegs || cached.segs !== undefined)) return cached;

    const maxM = state.minutes * tp.costPerMin;          // 届くかどうかの上限（費用の単位：徒歩は m、車は秒）
    const radiusM = state.minutes * tp.circleMPerMin;    // 直線距離の円の半径（m）。徒歩では maxM と同じ
    const loc = rec.graph.locate(p.lon, p.lat);
    const noRoad = loc.nodes.length === 0;       // 結びつけの上限（徒歩 150 m、車は snapMaxM）以内に道（ノード）がない
    const straight = new Float64Array(data.facilities.length);
    data.facilities.forEach((d, i) => { straight[i] = KotoWalk.distM(p.lon, p.lat, d.lon, d.lat, city.lat0); });

    let meters = null, segs = withSegs ? null : undefined;
    if (!noRoad) {
      // 候補ノードすべてを始点にした探索。dist は出発点からの費用（直線部分を含む）で、そのまま道の描画と施設の費用に使う
      const res = rec.graph.reachFrom(loc, maxM);
      meters = KotoWalk.facilityMetersFromDist(rec.snap, res.dist, maxM);
      if (withSegs) segs = rec.graph.reachedSegments(res.dist, maxM);
    }
    const c = { key, mode, point: p, minutes: state.minutes, maxM, radiusM, loc, noRoad, straight, meters, segs };
    subjCaches.set(mode, c);
    return c;
  }

  // もう一方の手段の数（見出しの数字の下の1行）：同じ地点・同じ分数・同じ絞り込みで届く施設数。
  // 手段が1つだけのとき、その手段にいまの分数がないとき、道がないときは null
  function otherModeCount(mask) {
    if (TRAVELS.length < 2) return null;
    const other = TRAVELS.find((tr) => tr.mode !== state.mode);
    if (!other || other.minutes.indexOf(state.minutes) < 0) return null;
    const o = computeSubjective(other.mode, false);
    if (!o || o.noRoad || !o.meters) return null;
    let n = 0;
    for (let i = 0; i < mask.length; i++) if (mask[i] && isFinite(o.meters[i])) n++;
    return { tr: other, n };
  }

  // 絞り込みを反映した、届く施設と円の中の施設
  //   reached: [{i, d, m}] 歩く距離 m の短い順
  //   inCircle: 円の中（直線距離 ≦ maxM、または歩いて届く）にある施設の数
  //   hollow: [{i, d, m: Infinity}] 円の中にあるが、道沿いでは届かない施設
  function summarize(s) {
    const mask = getFacilityMask();
    const reached = [], hollow = [];
    for (let i = 0; i < mask.length; i++) {
      if (!mask[i]) continue;
      const d = data.facilities[i];
      const m = s.meters ? s.meters[i] : Infinity;
      if (isFinite(m)) reached.push({ i, d, m });
      else if (s.straight[i] <= s.radiusM) hollow.push({ i, d, m });
    }
    reached.sort((a, b) => a.m - b.m || a.i - b.i);
    return { mask, reached, hollow, inCircle: reached.length + hollow.length };
  }

  // 費用（徒歩は m、車は秒）を分に直す（切り上げ、1分未満は1分）。一覧の「3分」とツールチップに使う
  const walkMinutes = (m) => Math.max(1, Math.ceil(m / COST_PER_MIN));
  const costLimit = (minutes) => minutes * COST_PER_MIN;          // 届くかどうかの上限（費用の単位）
  const circleRadiusM = (minutes) => minutes * CIRCLE_M_PER_MIN;  // 直線距離の円の半径（m）
  // 距離の書き方：徒歩はこれまでどおり m（「1,200 m」）。車は 1,000 m 以上を km で小数第1位まで（「6.7 km」。末尾の .0 は書かない）、未満は m
  function distText(m) {
    if (TRAVEL_MODE !== 'car' || m < 1000) return fmt(Math.round(m)) + ' m';
    return String(Math.round(m / 100) / 10) + ' km';
  }

  // 直線距離の円（半径 = 分数 × 80 m）。distM と同じ式で、緯度経度に直した点を結ぶ
  function circlePath(point, radiusM) {
    const n = 96;
    let dstr = '';
    for (let j = 0; j < n; j++) {
      const th = 2 * Math.PI * j / n;
      const q = projection([point.lon + radiusM * Math.cos(th) / M_PER_DEG_LON,
                            point.lat + radiusM * Math.sin(th) / M_PER_DEG_LAT]);
      dstr += (j ? 'L' : 'M') + q[0].toFixed(2) + ',' + q[1].toFixed(2);
    }
    return dstr + 'Z';
  }

  function roadsPath(segs) {
    const parts = [];
    for (let j = 0; j < segs.length; j += 4) {
      const a = projection([segs[j], segs[j + 1]]);
      const b = projection([segs[j + 2], segs[j + 3]]);
      parts.push('M' + a[0].toFixed(1) + ',' + a[1].toFixed(1) + 'L' + b[0].toFixed(1) + ',' + b[1].toFixed(1));
    }
    return parts.join('');
  }

  // 主観視点の点の説明（full = true はクリックしたとき。所在地を足す）
  function dotInfo(item, s, reached, full) {
    const d = item.d;
    const walkLine = reached
      ? WORDS.verb + '約' + walkMinutes(item.m) + '分' + (TRAVEL_MODE === 'car' ? '' : '（' + fmt(Math.round(item.m)) + ' m）')
      : '直線 ' + distText(s.straight[item.i]) + ' だが、道沿いでは届かない';
    return {
      title: d.name,
      sub: d.sub + '（' + d.cat + '）' + (full ? '\n' + d.addr : '') + '\n' + walkLine
    };
  }

  function renderSubjectiveMap() {
    const noPoint = !state.point;
    // 地点を選ぶ前は、全施設を薄く表示する（絞り込みは反映）。選んだあとは、届く施設だけを layers.subjective に描く
    layers.facilities.attr('display', noPoint ? null : 'none');
    facilitySel.classed('is-dim', noPoint).attr('display', (d) => (isVisible(d) ? null : 'none'));
    layers.roads.attr('display', null);
    layers.subjective.attr('display', null);
    renderMarker();

    const s = computeSubjective();
    layers.subjective.selectAll('*').remove();
    if (!s) {
      layers.roads.selectAll('*').remove();
      roadsKey = null;
      return;
    }

    // 歩いて届く道。座標は地点・分数・画面の大きさが変わったときだけ作り直す
    const rk = s.key + '|' + layoutVersion;
    if (rk !== roadsKey) {
      roadsKey = rk;
      layers.roads.selectAll('*').remove();
      if (s.segs && s.segs.length) {
        layers.roads.append('path').attr('class', 'walk-roads').attr('d', roadsPath(s.segs));
      }
    }

    // 直線距離の円（破線）
    layers.subjective.append('path').attr('class', 'subj-circle').attr('d', circlePath(s.point, s.radiusM));
    if (s.noRoad) return;

    // 円の中にあるが道沿いでは届かない施設（白抜き）→ 届く施設（緑）の順に重ねる
    const sm = summarize(s);
    const addDots = (items, cls, reached) => {
      const sel = layers.subjective.append('g').attr('class', cls).selectAll('circle').data(items).join('circle')
        .attr('class', 'subj-dot')
        .attr('cx', (it) => projection([it.d.lon, it.d.lat])[0].toFixed(2))
        .attr('cy', (it) => projection([it.d.lon, it.d.lat])[1].toFixed(2));
      bindFacilityDot(sel, (it, full) => dotInfo(it, s, reached, full));
    };
    addDots(sm.hollow, 'subj-hollow', false);
    addDots(sm.reached, 'subj-reached', true);
    applyTransform();     // 点の大きさを、いまの拡大率に合わせる
  }

  // 主観視点で、数字の代わりに見出しの位置へ出す案内（地点が未選択、読み込み中、失敗、歩ける道がない）。なければ null（タブを出す）
  function subjectiveMessage(s) {
    if (walk.error) return [walk.error, 'is-error'];
    if (!state.point) return ['地図をクリックするか、上の地点を選んでください', ''];
    if (!walk.graph) return [TRAVEL_TEXT.roads + 'のデータを読み込み中', ''];
    if (s && s.noRoad) return ['この近くに' + TRAVEL_TEXT.roads + 'のデータがありません', 'is-warn'];
    return null;
  }

  // 主観視点のパネルの部品（円との比較・タブ・タブの中身）を隠す。俯瞰視点と町丁目の比較のとき、主観視点で案内だけを出すとき
  function hideSubjectiveParts() {
    $('headline-other').hidden = true;
    $('sec-circle').hidden = true;
    $('panel-tabs').hidden = true;
    $('ppanel-reach').hidden = true;
    $('ppanel-compare').hidden = true;
    $('subj-compare').hidden = true;
    $('subj-list').hidden = true;
    $('blocks-filter').hidden = true;
    $('sec-headline').classList.remove('has-rule');
  }

  function renderSubjectivePanel() {
    $('sec-note').hidden = true;
    $('blocks-filter').hidden = true;

    d3.select('#subj-presets').selectAll('button')
      .attr('aria-pressed', (d) => String(!!state.point && state.point.preset === d.name));
    d3.select('#subj-minute-btns').selectAll('button')
      .attr('aria-pressed', (d) => String(state.minutes === d));
    syncBlockSelect();

    const s = computeSubjective();
    const msg = subjectiveMessage(s);
    if (msg) {
      showHeadlineMessage(msg[0], msg[1]);
      hideSubjectiveParts();      // 見出しの位置の案内だけ（タブも円との比較も出さない）。絞り込みは、地図に全施設を薄く出すときにも使うので、パネル直下に残す（placeFilter）
      $('sec-headline').classList.add('has-rule');
      listKey = null;
      return;
    }

    const sm = summarize(s);
    showHeadline(WORDS.verb + state.minutes + '分で届く施設', fmt(sm.reached.length), '');
    renderOtherMode(sm);
    renderCircle($('sec-circle'), s, sm);

    // タブ（状態は state.panelTab）と、選んでいるタブの中身だけを描く（隠れている側は、タブを切り替えたときに描く）
    $('sec-headline').classList.add('has-rule');
    $('panel-tabs').hidden = false;
    for (const key of PANEL_TABS) {
      const on = state.panelTab === key;
      const tab = $('ptab-' + key);
      tab.setAttribute('aria-selected', String(on));
      tab.tabIndex = on ? 0 : -1;
      $('ppanel-' + key).hidden = !on;
    }
    if (state.panelTab === 'compare') {
      $('subj-list').hidden = true;
      renderCompareTarget();
      renderCompare($('subj-compare'), s, sm);
    } else {
      $('subj-compare').hidden = true;
      renderList($('subj-list'), s, sm);
    }
  }

  // 「区内全体との比較」のタブの先頭：数える対象の大区分を1行で（絞り込みは別のタブにあるので、条件が見えなくならないようにする）
  //   すべて：「対象：13 大区分すべて」／3つまで：「対象：13 大区分のうち 3（公園・河川、教育、福祉）」／4つ以上：名前を3つまで書いて「ほか」／0：「対象：13 大区分のうち 0」
  function targetText() {
    const total = data.catList.length;
    const chosen = data.catList.filter((c) => state.cats.has(c.name)).map((c) => c.name);   // ボタンと同じ並び（件数の多い順）
    if (chosen.length === total) return '対象：' + total + ' 大区分すべて';
    let t = '対象：' + total + ' 大区分のうち ' + chosen.length;
    if (chosen.length > 0) {
      t += '（' + chosen.slice(0, TARGET_NAMES_MAX).join('、') + (chosen.length > TARGET_NAMES_MAX ? 'ほか' : '') + '）';
    }
    return t;
  }

  function renderCompareTarget() {
    $('compare-target').textContent = targetText();
  }

  // 地図の左下の凡例（主観視点：歩いて届く／円の中だが届かない／歩いて届く道／直線距離の円）。地点が選ばれていて、歩ける道があるときだけ
  function prepareSubjLegend() {
    const box = $('subj-legend');
    const s = state.view === 'subjective' ? computeSubjective() : null;
    const show = !!s && !s.noRoad && !walk.error;
    if (show && (!box.firstChild || box.dataset.mode !== state.mode)) {     // 手段を変えたら、文言（「車で届く」「歩いて届く」）を作り直す
      box.dataset.mode = state.mode;
      const ul = el('ul', 'bl-items');
      for (const [cls, text] of LEGEND_ITEMS) {
        const li = el('li', 'legend-item');
        li.append(el('span', 'key ' + cls), el('span', 'bl-text', text));
        ul.appendChild(li);
      }
      box.replaceChildren(el('p', 'bl-title', '地図の記号'), ul);
    }
    box.hidden = !show;
    placeLegend(box);
  }

  // #sec-filter の置き場所：俯瞰は #sec-note の前（パネル直下）、主観はタブを出しているとき #ppanel-reach の先頭（案内だけのときはパネル直下）、町丁目の比較は #blocks-filter の中
  function placeFilter() {
    const sec = $('sec-filter');
    if (state.view === 'subjective' && !subjectiveMessage(computeSubjective())) {
      const host = $('ppanel-reach');
      if (sec.parentNode !== host) host.insertBefore(sec, host.firstChild);
    } else if (state.view === 'blocks') {
      const host = $('blocks-filter-body');
      if (sec.parentNode !== host) host.appendChild(sec);
    } else {
      const panel = $('panel');
      if (sec.parentNode !== panel || sec.nextElementSibling !== $('city-notes-list')) panel.insertBefore(sec, $('city-notes-list'));   // データの注意（俯瞰）の前
    }
  }

  // もう一方の手段の数（見出しの数字の下、円との比較の文の前の1行）：車のとき「歩いて10分なら 2 施設」、徒歩のとき「車で10分なら 41 施設」。
  // 手段が1つだけのとき（江東区）、もう一方の手段にいまの分数がないときは出さない。この行で手段は変えない（切り替えは操作の帯）
  function renderOtherMode(sm) {
    const box = $('headline-other');
    const o = otherModeCount(sm.mask);
    if (!o) {
      box.hidden = true;
      box.replaceChildren();
      return;
    }
    box.replaceChildren(o.tr.verb + state.minutes + '分なら ', el('strong', null, fmt(o.n)), ' 施設');
    box.hidden = false;
  }

  // 円との比較：直線距離の円の中の施設数と、道沿いでは届かない施設数（見出しの数字の下の1文）
  function renderCircle(slot, s, sm) {
    slot.hidden = false;
    const p = el('p', 'circle-line');
    p.append('直線距離 ' + distText(s.radiusM) + ' の円の中には ');
    p.appendChild(el('strong', null, fmt(sm.inCircle)));
    p.append(' 施設');
    if (sm.hollow.length) {
      p.append('。うち ');
      p.appendChild(el('strong', null, fmt(sm.hollow.length)));
      p.append(' 施設は、道沿いでは' + state.minutes + '分で届かない');
    } else if (sm.inCircle > 0) {
      p.append('。すべて、道沿いでも' + state.minutes + '分で届く');
    }

    slot.replaceChildren(p);        // 地図の記号の凡例は、パネルではなく地図の左下（prepareSubjLegend）
  }

  // 届く施設の一覧：歩く分数の短い順
  function renderList(slot, s, sm) {
    slot.hidden = false;
    const key = s.key + '|' + Array.from(state.cats).sort().join(',');
    if (key === listKey && slot.firstChild) return;
    listKey = key;

    const h = el('h2', null, '届く施設の一覧');
    h.appendChild(el('span', 'h-note', '（' + TRAVEL_TEXT.listOrder + '・' + fmt(sm.reached.length) + ' 件）'));
    if (!sm.reached.length) {
      slot.replaceChildren(h, el('p', 'subj-message', WORDS.verb + state.minutes + '分で届く施設はありません。'));
      return;
    }
    const ul = el('ul', 'reach-list');
    ul.tabIndex = 0;
    ul.setAttribute('aria-label', '届く施設の一覧');
    // 幅 800px 以上では1件1行で、収まらない名前は「…」で省略される（CSS）。省略されている名前にカーソルを重ねたら、全体を出す
    ul.addEventListener('mouseover', (ev) => {
      const n = ev.target.closest && ev.target.closest('.rl-name');
      if (!n || (popOwner && popOwner.el === n)) return;
      if (n.scrollWidth > n.clientWidth + 1) showPop({ kind: 'name', el: n }); else hidePop();
    });
    ul.addEventListener('mouseout', (ev) => {
      const n = ev.target.closest && ev.target.closest('.rl-name');
      if (n && popOwner && popOwner.el === n && !n.contains(ev.relatedTarget)) hidePop();
    });
    for (const it of sm.reached) {
      const li = el('li');
      const t = el('span', 'rl-min', walkMinutes(it.m) + '分');
      t.title = TRAVEL_MODE === 'car' ? '約 ' + (it.m / 60).toFixed(1) + ' 分' : '約 ' + fmt(Math.round(it.m)) + ' m';
      li.append(t, el('span', 'rl-name', it.d.name + '（' + it.d.sub + '）'));
      ul.appendChild(li);
    }
    slot.replaceChildren(h, ul);
  }

  // --- 区内全体との比較 ---

  // 比較の欄の骨組みは1回だけ作る（基準のボタンのフォーカスを、描き直しで失わないため）
  function buildCompare() {
    const slot = $('subj-compare');
    slot.hidden = true;
    slot.replaceChildren();

    const head = el('div', 'compare-head');       // 見出しの代わりにタブ「区内全体との比較」がある。基準のボタンだけ置く
    const grp = el('div', 'basis');
    grp.id = 'compare-basis';
    grp.setAttribute('role', 'group');
    grp.setAttribute('aria-label', '比較の基準');
    grp.appendChild(el('span', 'basis-label', '基準'));
    for (const c of BASIS_CHOICES) {
      const b = el('button', null, c.label);
      b.type = 'button';
      b.dataset.basis = c.key;
      b.addEventListener('click', () => setState({ basis: c.key }));
      grp.appendChild(b);
    }
    head.appendChild(grp);

    // 年代（人口基準のときだけ）。基準の下に1行。1行に収まらない幅では折り返す。人口に年代の項目がない自治体（city.json の population.age が false）では作らない
    const ages = el('div', 'ages');
    ages.id = 'compare-age';
    ages.setAttribute('role', 'group');
    ages.setAttribute('aria-label', '年代');
    ages.appendChild(el('span', 'basis-label', '年代'));
    for (const c of AGE_CHOICES) {
      const b = el('button', null, c.label);
      b.type = 'button';
      b.dataset.age = c.key;
      b.addEventListener('click', () => setState({ age: c.key }));
      ages.appendChild(b);
    }

    const wait = el('p', 'subj-message compare-wait', WORDS.insideAll + 'を計算中');
    wait.id = 'compare-wait';
    wait.setAttribute('role', 'status');
    const empty = el('p', 'subj-message compare-empty', '大区分を1つ以上選ぶと、比較を表示します');
    empty.id = 'compare-empty';

    const body = el('div', 'compare-body');
    body.id = 'compare-body';
    const sentence = el('p', 'compare-sentence');
    sentence.id = 'compare-sentence';
    sentence.setAttribute('aria-live', 'polite');
    const chart = el('div', 'compare-chart');
    chart.id = 'compare-chart';
    // 図の下の注記：基準と年代ごとに決まった1行を常に出す。3つを同じ場所に重ねて、いま出すもの以外は見えなくする
    // （高さは3つのうち最大のもの。幅が狭くて折り返すときも、切り替えで行数と位置が変わらない）
    const note = el('p', 'compare-note');
    note.id = 'compare-note';
    for (const key of Object.keys(COMPARE_NOTES)) {
      const t = el('span', 'note-text', COMPARE_NOTES[key]);
      t.dataset.note = key;
      note.appendChild(t);
    }
    // 文の高さをそろえるための、見えない測定用の文（renderCompare が全パターンの文を入れて高さを測る）
    const sizer = el('div', 'compare-sentence compare-sizer');
    sizer.id = 'compare-sizer';
    sizer.setAttribute('aria-hidden', 'true');
    body.append(sentence, chart, note, sizer);

    // メッシュ人口の自治体では、基準は人口だけ（「基準」の切り替えと年代のボタンは出さない）
    slot.append(...(MESH ? [] : [head]), ...(city.population.age === false ? [] : [ages]), wait, empty, body);

    // 欄の幅が変わったら、図を描き直す（フォントの大きさを保つため、図の座標は実際の幅で作る）
    if (window.ResizeObserver) {
      new ResizeObserver(() => {
        if (!loaded || state.view !== 'subjective' || state.panelTab !== 'compare' || slot.hidden) return;
        const w = Math.round(slot.clientWidth);
        if (w > 0 && Math.abs(w - compareWidth) > 1) render();
      }).observe(slot);
    }
  }

  // 'wait'（計算中・失敗）| 'empty'（大区分が未選択）| 'body'（文と図）
  function setCompareMode(mode) {
    $('compare-wait').hidden = mode !== 'wait';
    $('compare-empty').hidden = mode !== 'empty';
    $('compare-body').hidden = mode !== 'body';
    if ($('compare-basis')) $('compare-basis').hidden = mode !== 'body';
    if ($('compare-age')) $('compare-age').hidden = mode !== 'body';
  }

  // 年代ごとの格子点の重み：KotoWalk.weightsFor(grid, gridReach.ok, 各町丁目の age の値)。
  // 'all' は gridReach.weight（人口）をそのまま使う。年代の重みは絞り込み・地点・分数に依存しないので、年代ごとに1回だけ作る
  function ageWeights(key) {
    if (key === 'all') return walk.gridReach.weight;
    if (!ageWeightsCache || ageWeightsCache.gridReach !== walk.gridReach) {
      ageWeightsCache = { gridReach: walk.gridReach, byKey: {} };
    }
    if (!ageWeightsCache.byKey[key]) {
      const values = data.blocks.features.map((f) => f.properties.age[key]);   // features と同じ順
      ageWeightsCache.byKey[key] = KotoWalk.weightsFor(walk.grid, walk.gridReach.ok, values);
    }
    return ageWeightsCache.byKey[key];
  }

  // メッシュ人口の注記：「令和2年国勢調査の 250 m メッシュ人口。道につながらない 4 人を除く」。
  // 人数は gridReach の ok = 0 の地点の人口の合計（walk.unlinkedPop）。0 のときは後半を書かない
  function meshNoteText() {
    const pop = city.population, n = Math.round(walk.unlinkedPop || 0);
    if (!(n > 0) || !pop.noteUnlinked) return pop.note;
    return pop.note + '。' + pop.noteUnlinked.replace('{n}', fmt(n));
  }

  // 文の主語と図の縦軸の名前：人口基準は「区民」（年代を選んでいれば「15歳未満の区民」など）、面積基準は「区内の地点」
  function currentAge() { return AGE_CHOICES.find((c) => c.key === state.age) || AGE_CHOICES[0]; }

  // 割合（0〜1）を整数の % で書く。0 より大きく 0.5% 未満は「1%未満」、99.5% 以上 100% 未満は「99%超」
  function pctText(share) {
    const p = share * 100;
    if (p >= 100 - 1e-9) return '100%';
    if (p <= 0) return '0%';
    if (p < 0.5) return '1%未満';
    if (p >= 99.5) return '99%超';
    return Math.round(p) + '%';
  }

  function renderCompare(slot, s, sm) {
    slot.hidden = false;
    if (walk.gridStatus === 'error') {
      $('compare-wait').textContent = WORDS.insideAll + 'の計算に失敗しました。';
      setCompareMode('wait');
      return;
    }
    if (walk.gridStatus !== 'ready') {
      $('compare-wait').textContent = WORDS.insideAll + 'を計算中';
      setCompareMode('wait');
      return;
    }
    if (sm.mask.indexOf(1) < 0) {                // 大区分が1つも選ばれていない
      setCompareMode('empty');
      return;
    }
    setCompareMode('body');

    slot.querySelectorAll('.basis button').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.basis === state.basis));
    });
    // 年代：人口基準のときだけ見せる（面積基準では見えなくする。行の高さは保つので、切り替えても下の要素は動かない。
    // 選んでいた年代は state に残る）
    if ($('compare-age')) $('compare-age').classList.toggle('is-off', state.basis !== 'pop');
    slot.querySelectorAll('.ages button').forEach((b) => {
      b.setAttribute('aria-pressed', String(b.dataset.age === state.age));
    });
    // 図の下の注記
    const noteKey = MESH ? 'popAll' : (state.basis === 'area' ? 'area' : (state.age === 'all' ? 'popAll' : 'popAge'));
    $('compare-note').querySelectorAll('.note-text').forEach((t) => {
      const on = t.dataset.note === noteKey;
      if (MESH && t.dataset.note === 'popAll') t.textContent = meshNoteText();
      t.classList.toggle('is-on', on);
      t.setAttribute('aria-hidden', String(!on));
    });

    const value = sm.reached.length;
    const counts = KotoWalk.countReach(walk.gridReach, sm.mask, s.maxM);
    // 人口基準は gridReach.weight（年代を選んだときは、その年代の人口で付け直した重み）、
    // 面積基準は gridReach.ok（川や海の上の格子点 = 0 は数えない）
    const basis = MESH ? 'pop' : state.basis;     // メッシュ人口では人口基準だけ
    const weights = basis === 'pop' ? ageWeights(state.age) : walk.gridReach.ok;
    const share = KotoWalk.shareBelow(counts, weights, value);   // {below, equal}
    const who = basis === 'pop' ? currentAge().who : WORDS.insidePoints;

    const sentence = $('compare-sentence');
    fillSentence(sentence, who, share, value);

    // 文の高さ：基準と年代のどれを選んでも同じにする（折り返しの行数が変わっても、下の要素が動かない）。
    // 全パターン（人口基準の5つの年代と面積基準）の文を、見えない測定用の要素に入れて高さを測り、最大に合わせる
    const sizer = $('compare-sizer');
    let tallest = 0;
    const variants = AGE_CHOICES.map((c) => [c.who, KotoWalk.shareBelow(counts, ageWeights(c.key), value)])
      .concat(MESH ? [] : [[WORDS.insidePoints, KotoWalk.shareBelow(counts, walk.gridReach.ok, value)]]);
    for (const [w, sh] of variants) {
      fillSentence(sizer, w, sh, value);
      tallest = Math.max(tallest, sizer.offsetHeight);
    }
    sizer.replaceChildren();
    sentence.style.minHeight = tallest + 'px';

    drawCompare($('compare-chart'), counts, weights, value, sentence.textContent);
  }

  // 文を box に書く。who は文の主語（「区民」「15歳未満の区民」「区内の地点」）
  function fillSentence(box, who, share, value) {
    // 割合の数字。色つきの四角は、図の面の色（濃い = 少ない、中間 = 同じ数）と対応する
    const strong = (swCls, text) => {
      const e = el('strong');
      const sw = el('i', 'sw ' + swCls);
      sw.setAttribute('aria-hidden', 'true');
      e.append(sw, text);
      return e;
    };
    // 句の途中で改行しないよう、まとまりごとに nb（折り返さない）で包む
    const nb = (...parts) => { const e = el('span', 'nb'); e.append(...parts); return e; };
    box.replaceChildren();
    if (value === 0) {
      // 届く施設が 0：「より少ない」はあり得ないので、同じ状況（0）の割合を書く
      box.append(nb('ここから届く施設は 0。'),
        nb(who + 'の ', strong('sw-equal', pctText(share.equal)), ' が同じ状況です'));
    } else {
      box.append(nb(who + 'の ', strong('sw-below', pctText(share.below)), ' は、'),
        nb('ここより届く施設が少ない'),
        nb('（同じ数は ', strong('sw-equal', pctText(share.equal)), '）'));
    }
  }

  // 区内全体との比較の図：横軸は届く施設数（0 から最大値まで、1件刻み）、縦軸は割合（%）。
  // 1件刻みの階段状の面で、「ここ」より左（少ない）を濃く、同じ値を中間、右（多い）を薄く塗る。
  // 濃い面の面積の合計 = 文の「少ない」の割合（below）、中間 = 「同じ数」（equal）。
  function drawCompare(box, counts, weights, value, label) {
    const width = Math.max(260, Math.round($('subj-compare').clientWidth) || 360);
    compareWidth = width;
    // 縦軸の名前（「区民の割合（%）」「15歳未満の区民の割合（%）」「地点の割合（%）」）は、基準や年代にかかわらず、
    // 図の左上に横書きで1行置く（縦書きにすると図の高さを超えるため）。その行の分だけ上の余白を広げる。
    // 図の高さは常に同じなので、切り替えても図の大きさと下の要素の位置は変わらない
    const titleRow = 22;
    const height = 153 + titleRow;
    const m = { top: 24 + titleRow, right: 12, bottom: 45, left: 64 };
    const iw = width - m.left - m.right, ih = height - m.top - m.bottom;

    // 施設数ごとの割合（%）。重みが 0 の点は数えない（図の右端は、実際に分布がある最大の施設数）
    let maxV = value, total = 0;
    for (let i = 0; i < counts.length; i++) {
      if (weights[i] > 0) { total += weights[i]; if (counts[i] > maxV) maxV = counts[i]; }
    }
    const sums = new Float64Array(maxV + 1);
    for (let i = 0; i < counts.length; i++) if (weights[i] > 0) sums[counts[i]] += weights[i];
    const pcts = Array.from(sums, (v) => (total > 0 ? 100 * v / total : 0));

    // 施設数 v の面は、x が v - 0.5 から v + 0.5（整数の目盛りが面の中央に来る）
    const x = d3.scaleLinear().domain([-0.5, maxV + 0.5]).range([0, iw]);
    const y = d3.scaleLinear().domain([0, d3.max(pcts) || 1]).nice(3).range([ih, 0]);
    const xStep = Math.max(1, d3.tickStep(0, maxV, 6));
    const xTicks = d3.range(0, maxV + 1, xStep);
    const last = xTicks[xTicks.length - 1];
    if (maxV - last >= Math.max(3, xStep / 2)) xTicks.push(maxV);    // 最大値の目盛り
    const yTicks = y.ticks(3);
    const pctFmt = d3.format('~g');
    const f2 = (n) => n.toFixed(2);

    const svgC = d3.create('svg')
      .attr('class', 'compare-svg')
      .attr('viewBox', '0 0 ' + width + ' ' + height)
      .attr('width', '100%')
      .attr('role', 'img')
      .attr('data-ih', ih).attr('data-ymax', y.domain()[1]).attr('data-maxv', maxV)
      .attr('aria-label', WORDS.inside + (MESH ? 'の人が住むメッシュの中心ごとに、' : 'の格子点ごとに、') + WORDS.verb + '届く施設数の分布を、1施設刻みの階段状の面で示した図。' + label + '。');
    const g = svgC.append('g').attr('transform', 'translate(' + m.left + ',' + m.top + ')');

    // 目盛りの線と文字
    g.append('g').attr('class', 'ax-grid').selectAll('line').data(yTicks).join('line')
      .attr('x1', 0).attr('x2', iw).attr('y1', (d) => y(d)).attr('y2', (d) => y(d));
    g.append('g').attr('class', 'ax-y').selectAll('text').data(yTicks).join('text')
      .attr('x', -8).attr('y', (d) => y(d)).attr('dy', '0.32em').attr('text-anchor', 'end')
      .text((d) => pctFmt(d) + '%');

    // 階段状の面：from〜to（施設数、両端を含む）
    const area = (cls, from, to) => {
      if (from > to) return;
      let d = 'M' + f2(x(from - 0.5)) + ',' + f2(ih);
      for (let v = from; v <= to; v++) {
        const yy = f2(y(pcts[v]));
        d += 'L' + f2(x(v - 0.5)) + ',' + yy + 'L' + f2(x(v + 0.5)) + ',' + yy;
      }
      d += 'L' + f2(x(to + 0.5)) + ',' + f2(ih) + 'Z';
      const vals = pcts.slice(from, to + 1);
      g.append('path').attr('class', cls).attr('d', d)
        .attr('data-from', from).attr('data-to', to)
        .attr('data-values', vals.join(','))
        .attr('data-pct', d3.sum(vals));
    };
    area('area-below', 0, value - 1);
    area('area-equal', value, value);
    area('area-above', value + 1, maxV);

    g.append('line').attr('class', 'ax-base').attr('x1', 0).attr('x2', iw).attr('y1', ih).attr('y2', ih);
    g.append('g').attr('class', 'ax-x').selectAll('text').data(xTicks).join('text')
      .attr('x', (d) => x(d)).attr('y', ih + 18).attr('text-anchor', 'middle').text((d) => d);
    g.append('g').attr('class', 'ax-tick').selectAll('line').data(xTicks).join('line')
      .attr('x1', (d) => x(d)).attr('x2', (d) => x(d)).attr('y1', ih).attr('y2', ih + 5);

    // 選んだ地点の値：縦線と「ここ：N施設」。縦線の位置が横軸の値（届く施設数）であることを、数値で示す
    // （文の割合は、縦線より左の面の合計で、軸の目盛りの値ではない）
    const vx = x(value);
    g.append('line').attr('class', 'here-line').attr('x1', vx).attr('x2', vx).attr('y1', -3).attr('y2', ih);
    const hereText = 'ここ：' + fmt(value) + '施設';
    const half = hereText.length * 8.5;        // 文字の幅の半分のおおよそ（px）
    const anchor = vx < half ? 'start' : (vx > iw - half ? 'end' : 'middle');
    g.append('text').attr('class', 'here-label')
      .attr('x', anchor === 'start' ? vx - 4 : (anchor === 'end' ? vx + 4 : vx)).attr('y', -5)
      .attr('text-anchor', anchor).text(hereText);

    // 軸の名前と単位
    svgC.append('text').attr('class', 'ax-title')
      .attr('x', m.left + iw / 2).attr('y', height - 5).attr('text-anchor', 'middle')
      .text('届く施設数（施設）');
    svgC.append('text').attr('class', 'ax-title ax-title-y')
      .attr('x', 2).attr('y', 17).attr('text-anchor', 'start')
      .text((MESH || state.basis === 'pop' ? currentAge().who : '地点') + 'の割合（%）');

    box.replaceChildren(svgC.node());
  }

  // 選んだ地点のラベル：その地点の町丁目名。
  //   用意した地点・ドロップダウンで選んだとき：その町丁目名
  //   地図のクリックで選んだとき：その地点を含む町丁目の名前
  //   どの町丁目にも入らないとき（川や海の上、区の外）：「選んだ地点」
  const POINT_FALLBACK_LABEL = '選んだ地点';
  let pointLabelCache = { key: null, label: POINT_FALLBACK_LABEL };
  function pointLabel(point) {
    if (point.preset) return point.preset;
    const key = point.lon + '|' + point.lat;
    if (pointLabelCache.key !== key) {
      const ll = [point.lon, point.lat];
      const hit = data.blocks.features.find((f) => d3.geoContains(f, ll));
      pointLabelCache = { key, label: hit ? hit.properties.name : POINT_FALLBACK_LABEL };
    }
    return pointLabelCache.label;
  }

  // 地点の印と町丁目名のラベル（両方の視点で、地点があれば描く）
  function renderMarker() {
    if (!markerSel) return;
    if (!state.point) {
      markerSel.attr('display', 'none');
      return;
    }
    markerSel.select('.marker-label').text(pointLabel(state.point));
    markerSel.attr('display', null);
    placeMarker();
  }

  // --- 町丁目の比較（3つ目の視点）---

  const fmtMedian = (m) => (Number.isInteger(m) ? String(m) : m.toFixed(1));     // 中央値は、地点の数が偶数のとき .5 になることがある
  const fmtBlockValue = (r) => fmtMedian(r.median) + '（' + r.min + '〜' + r.max + '）';

  // 中央値の塗り分けの区切り（人が住む町丁目の中央値で決める）：
  //   1段目は中央値が 1 未満（0 と 0.5）で、凡例は「1 未満」。残りの4段は、1 から最大値（maxMedian）までを4等分。最大値が 5 未満のときは 1 件刻みで、ある分の段だけ。
  //   凡例は整数の範囲で書くので、中央値は整数部（小数 .5 は切り捨て）で段階に入れる。段階 i は整数 lo〜hi。
  //   最後の段の上端は、見出しの数字の上端と同じ値（maxMedian。小数 .5 のときは小数のまま）で書く（「72〜94.5」）
  function blockBins(maxMedian) {
    const top = Math.floor(maxMedian + 1e-9);
    const bins = [{ lo: 0, hi: 0 }];
    if (top >= 1) {
      if (maxMedian < BLOCK_FEW_MAX) {
        for (let v = 1; v <= top; v++) bins.push({ lo: v, hi: v });
      } else {
        const n = BLOCK_LEVELS - 1;
        const w = (maxMedian - 1) / n;
        for (let i = 0; i < n; i++) {
          bins.push({ lo: Math.ceil(1 + i * w - 1e-9), hi: i === n - 1 ? top : Math.ceil(1 + (i + 1) * w - 1e-9) - 1 });
        }
      }
    }
    bins.forEach((b, k) => {
      if (k === 0) { b.label = BLOCK_LOW_TEXT; return; }
      const hiText = k === bins.length - 1 ? fmtMedian(maxMedian) : String(b.hi);
      b.label = String(b.lo) === hiText ? hiText : b.lo + '〜' + hiText;
    });
    return bins;
  }

  // 町丁目ごとの値（いまの条件）。格子点ごとの計算が終わるまで null。
  // 分数・絞り込み・gridReach が変わったときだけ計算し直す（blockStats は町丁目の数 155 の配列。1ミリ秒前後）。
  // 返す値：{key, gridReach, stats, rows, orders, bins, minMedian, maxMedian, axisMax, under1, under1Names, total, validCount, noPopCount, naCount, maskCount}
  //   stats = KotoWalk.blockStats の結果 {n, min, median, max}（町丁目の順は blocks.geojson と同じ）
  //   rows[i] = {i, key, name, pop, n, valid, kind, min, median, max, rank, level}
  //     valid = 計算できる地点が1つ以上。kind = 'pop'（人が住む町丁目：人口 1 以上で valid）| 'nopop'（人口 0）| 'na'（人口 1 以上で計算できない）
  //     rank は人が住む町丁目の中での「届く施設が多い順」の順位（同じ中央値は同じ順位）。level は塗り分けの段階（人が住む町丁目だけ）
  //   orders.desc / orders.asc = 人が住む町丁目の並び（rows の添字。中央値の順、同じ値は blocks.geojson の順）
  //   orders.nopop = 人口 0 の町丁目（blocks.geojson の順。並びの切り替えの影響を受けない）、orders.na = 計算できない町丁目
  function computeBlocks() {
    if (!data.blocks || walk.gridStatus !== 'ready' || !walk.gridReach) return null;
    const key = state.minutes + '|' + Array.from(state.cats).sort().join(',');
    if (blocksCache && blocksCache.gridReach === walk.gridReach && blocksCache.key === key) return blocksCache;

    const feats = data.blocks.features;
    const mask = getFacilityMask();
    const counts = KotoWalk.countReach(walk.gridReach, mask, costLimit(state.minutes));
    const stats = KotoWalk.blockStats(walk.grid, walk.gridReach.ok, counts, feats.length);

    const rows = feats.map((f, i) => {
      const n = stats.n[i], pop = f.properties.pop;
      return {
        i, key: f.properties.key, name: f.properties.name, pop,
        n, valid: n > 0, kind: pop < 1 ? 'nopop' : (n > 0 ? 'pop' : 'na'),
        min: stats.min[i], median: stats.median[i], max: stats.max[i], rank: null, level: -1
      };
    });
    const living = rows.filter((r) => r.kind === 'pop');
    const desc = living.slice().sort((a, b) => b.median - a.median || a.i - b.i);
    let prev = null, rank = 0;
    desc.forEach((r, k) => { if (r.median !== prev) { rank = k + 1; prev = r.median; } r.rank = rank; });
    const asc = living.slice().sort((a, b) => a.median - b.median || a.i - b.i);
    const nopop = rows.filter((r) => r.kind === 'nopop');
    const na = rows.filter((r) => r.kind === 'na');

    const maxMedian = living.length ? d3.max(living, (r) => r.median) : 0;
    const minMedian = living.length ? d3.min(living, (r) => r.median) : 0;
    const bins = blockBins(maxMedian);
    for (const r of living) {
      const f = Math.floor(r.median + 1e-9);
      const lv = bins.findIndex((b) => f <= b.hi);
      r.level = lv < 0 ? bins.length - 1 : lv;
    }
    const lowRows = living.filter((r) => r.median < 1);       // 中央値が 1 未満（凡例の1段目）
    const validAll = rows.filter((r) => r.valid);
    blocksCache = {
      key, gridReach: walk.gridReach, stats, rows,
      orders: { desc: desc.map((r) => r.i), asc: asc.map((r) => r.i), nopop: nopop.map((r) => r.i), na: na.map((r) => r.i) },
      bins, minMedian, maxMedian,
      axisMax: validAll.length ? d3.max(validAll, (r) => r.max) : 0,       // 横棒の横軸は 0 から、全町丁目（人口 0 も含む）の「最大」の最大値まで
      under1: lowRows.length, under1Names: lowRows.map((r) => r.name),
      total: rows.length, validCount: living.length, noPopCount: nopop.length, naCount: na.length,
      maskCount: mask.reduce((a, v) => a + v, 0)
    };
    return blocksCache;
  }

  // いまの地点を含む町丁目の添字（なければ -1）。用意した地点・ドロップダウンで選んだときは、その町丁目
  function currentBlockIndex() {
    const p = state.point;
    if (!p || !data.blocks) return -1;
    const feats = data.blocks.features;
    if (p.preset) {
      const i = feats.findIndex((f) => f.properties.name === p.preset);
      if (i >= 0) return i;
    }
    const key = p.lon + '|' + p.lat;
    if (pointBlockCache.key !== key) {
      const ll = [p.lon, p.lat];
      pointBlockCache = { key, index: feats.findIndex((f) => d3.geoContains(f, ll)) };
    }
    return pointBlockCache.index;
  }

  // 地図の町丁目のツールチップ（町丁目名の下）：中央値（最小〜最大）と人口
  function blockTooltipText(idx) {
    const pop = '人口 ' + fmt(data.blocks.features[idx].properties.pop) + ' 人';
    const b = computeBlocks();
    if (!b) return pop;
    const r = b.rows[idx];
    if (!r.valid) return BLOCK_NA_TEXT + '\n' + pop;
    if (r.kind === 'nopop') return '中央値 ' + fmtMedian(r.median) + ' 施設（最小 ' + r.min + '〜最大 ' + r.max + '）\n' + pop + '（順位なし）';
    return '中央値 ' + fmtMedian(r.median) + ' 施設（最小 ' + r.min + '〜最大 ' + r.max + '）\n' + pop;
  }

  // 一覧の行を、スクロールする枠の中で見える位置に動かす（center = true は枠の中央へ）。幅 800px 未満は一覧がページ全体のスクロールなので動かさない
  function scrollRowIntoView(row, center) {
    if (!row || narrow.matches) return;
    const ul = $('blocks-ul');
    if (ul.clientHeight === 0) return;
    const u = ul.getBoundingClientRect(), r = row.getBoundingClientRect();
    if (center) ul.scrollTop += (r.top + r.height / 2) - (u.top + u.height / 2);
    else if (r.top < u.top) ul.scrollTop -= u.top - r.top;
    else if (r.bottom > u.bottom) ul.scrollTop += r.bottom - u.bottom;
  }

  // 町丁目の強調：地図の縁と一覧の行を同時に。idx = null で消す。一覧はスクロールしない（カーソルが地図を横切るたびに一覧が動かないように）
  // チャートのときは、地図の縁の代わりに、図の同じ印を強調する。withName = true（一覧の行から重ねたとき）は、その町丁目名を印の上に出す
  function highlightBlock(idx, withName) {
    document.querySelectorAll('#blocks-ul .block-row.is-hover').forEach((e) => e.classList.remove('is-hover'));
    if (highlightSel) highlightSel.attr('display', 'none');
    clearChartHover();
    if (idx == null || idx < 0 || state.view !== 'blocks' || !data.blocks) return;
    if (chartInfo) chartHover(idx, !!withName);
    else highlightSel.attr('d', path(data.blocks.features[idx])).attr('display', null);
    const row = document.querySelector('#blocks-ul .block-row[data-index="' + idx + '"]');
    if (row) row.classList.add('is-hover');
  }

  // その町丁目の代表点（cx, cy）を地点にして主観視点へ（地図の面のクリックと、一覧の行のクリックで共通）
  // byKeyboard = true（行を Enter・Space で選んだとき）は、押したボタンが消えるので、フォーカスを切り替えの「主観視点」ボタンに移す
  function selectBlock(idx, byKeyboard) {
    if (idx == null || idx < 0 || !data.blocks) return;
    const p = data.blocks.features[idx].properties;
    clearHover();
    setPoint({ lon: p.cx, lat: p.cy, preset: p.name }, { switchToSubjective: true });
    if (byKeyboard) $('btn-subjective').focus({ preventScroll: true });
  }

  // 町丁目の比較から出るとき：塗り分け・凡例・一覧を片づける
  function leaveBlocksView() {
    $('blocks-list').hidden = true;
    $('blocks-filter').hidden = true;
    $('blocks-legend').hidden = true;
    removeBlocksChart();
    $('blocks-chart-msg').hidden = true;
    blocksListKey = null;
    blocksListSort = null;
    if (blocksPainted) {
      blockSel.attr('class', 'chome').order();       // 1段目の面を前に出していたので、blocks.geojson の順に戻す
      blocksPainted = false;
    }
  }

  function renderBlocksMap() {
    layers.facilities.attr('display', 'none');
    layers.roads.attr('display', 'none');
    layers.roads.selectAll('*').remove();
    roadsKey = null;
    layers.subjective.attr('display', 'none');
    layers.subjective.selectAll('*').remove();
    renderMarker();       // 地点が選ばれているときは、その印とラベル

    // 町丁目の面を中央値の5段階で塗り分ける（色は CSS の choro-0〜4）。計算できない町丁目は灰色（choro-na）。計算中はすべて灰色
    const b = computeBlocks();
    // 大区分が1つも選ばれていないとき（b.maskCount = 0）は、比較する値がないので、すべて灰色の面（斜線もなし）で凡例は出さない
    const none = !b || b.maskCount === 0;
    // 人口 0 の町丁目は灰色の面に斜線（is-nopop）。計算できない町丁目は灰色（choro-na）
    blockSel.attr('class', (d, i) => {
      if (none) return 'chome choro-na';
      const r = b.rows[i];
      return r.kind === 'nopop' ? 'chome is-nopop' : (r.kind === 'pop' ? 'chome choro-' + r.level : 'chome choro-na');
    });
    // 1段目（濃い緑の縁取り）は、隣の面の白い縁に隠れないよう前に出す
    blockSel.filter('.choro-0').raise();
    blocksPainted = true;
  }

  // 凡例（町丁目の比較）：置き場所と中身。地図の場所の大きさを測る前に決める（render() の先頭）
  function prepareBlocksLegend() {
    const b = computeBlocks();
    renderBlocksLegend(!b || b.maskCount === 0 ? null : b);
  }

  // 凡例の置き場所：幅 800px 以上の地図は、地図の左下に重ねる。幅 800px 未満の地図と、町丁目の比較のチャート（幅によらず）は、図に重ねず、その下（出典の上）に横に並べる
  function placeLegend(box) {
    const map = $('map');
    const below = narrow.matches || (box.id === 'blocks-legend' && state.view === 'blocks' && state.blockDisplay === 'chart');
    box.classList.toggle('is-below', below);
    if (below) {
      if (box.parentNode !== map.parentNode) map.parentNode.insertBefore(box, $('source'));
    } else if (box.parentNode !== map) {
      map.insertBefore(box, $('map-status'));
    }
  }
  function placeBlocksLegend() { placeLegend($('blocks-legend')); placeLegend($('subj-legend')); }

  function renderBlocksLegend(b) {
    const box = $('blocks-legend');
    placeLegend(box);
    if (!b) { box.hidden = true; return; }
    box.hidden = false;
    const ul = el('ul', 'bl-items');
    const item = (cls, text) => {
      const li = el('li');
      const sw = el('i', 'bl-sw ' + cls);
      sw.setAttribute('aria-hidden', 'true');
      li.append(sw, el('span', 'bl-text', text));
      return li;
    };
    b.bins.forEach((bin, k) => ul.appendChild(item('choro-' + k, bin.label)));
    if (b.noPopCount > 0) ul.appendChild(item('is-nopop', BLOCK_NOPOP_TEXT));
    if (b.naCount > 0) ul.appendChild(item('choro-na', BLOCK_NA_TEXT));
    box.replaceChildren(el('p', 'bl-title', '町丁目の中央値（施設）'), ul);
  }

  function renderBlocksPanel(entering) {
    $('sec-note').hidden = true;
    hideSubjectiveParts();
    $('blocks-list').hidden = false;
    $('blocks-filter').hidden = false;
    $('sec-headline').classList.add('has-rule');
    // 絞り込みの折りたたみの見出し行：「施設の大区分：すべて（13）」「施設の大区分：13 のうち 3 を選択」。開閉の状態は DOM（open）が持つので、視点を出入りしても保つ
    const nCat = state.cats.size, nAll = data.catList.length;
    $('blocks-filter-summary').textContent = '施設の大区分：' + (nCat === nAll ? 'すべて（' + nAll + '）' : nAll + ' のうち ' + nCat + ' を選択');
    listKey = null;
    d3.select('#subj-minute-btns').selectAll('button')
      .attr('aria-pressed', (d) => String(state.minutes === d));
    $('blocks-sort-desc').setAttribute('aria-pressed', String(state.blockSort === 'desc'));
    $('blocks-sort-asc').setAttribute('aria-pressed', String(state.blockSort === 'asc'));

    const lead = WORDS.verb + state.minutes + '分で届く施設（町丁目ごとの中央値）';
    const b = computeBlocks();
    if (walk.error) {
      showHeadlineMessage(walk.error, 'is-error');
    } else if (!b) {
      showHeadline(lead, '—', '');
    } else if (b.maskCount === 0) {
      showHeadlineMessage(CATS_NONE_TEXT);          // 大区分が1つも選ばれていないとき：数字の代わりに案内（主観視点で地点が未選択のときと同じ出し方）
    } else {
      showHeadline(lead, b.validCount ? fmtMedian(b.minMedian) + '〜' + fmtMedian(b.maxMedian) : '—',
        '人が住む ' + fmt(b.validCount) + ' 町丁目のうち、中央値が 1 未満は ' + fmt(b.under1));
    }
    renderBlocksList(b, entering);
  }

  // 一覧と図の代わりに出す案内（比較する値がないとき）。なければ null
  function blocksNotice(b) {
    if (walk.error) return { text: walk.error, cls: 'is-error' };
    if (walk.gridStatus === 'error') return { text: WORDS.insideAll + 'の計算に失敗しました。', cls: 'is-error' };
    if (!b) return { text: WORDS.insideAll + 'を計算中' };          // 格子点ごとの計算が終わるまで
    if (b.maskCount === 0) return { text: CATS_NONE_TEXT };
    return null;
  }

  // 町丁目の一覧：順位、町丁目名、横棒（中央値。その上に最小〜最大の線）、値「12（3〜20）」
  function renderBlocksList(b, entering) {
    const msg = $('blocks-msg'), ul = $('blocks-ul');
    const notice = blocksNotice(b);
    if (notice) {
      msg.textContent = notice.text;
      msg.className = 'subj-message' + (notice.cls ? ' ' + notice.cls : '');
      msg.hidden = false;
      ul.hidden = true;
      blocksListKey = null;
      return;
    }
    msg.hidden = true;
    ul.hidden = false;

    const cur = currentBlockIndex();
    const key = b.key + '|' + state.blockSort + '|' + cur;
    if (key === blocksListKey && ul.firstChild) return;
    const sortChanged = blocksListSort !== state.blockSort;
    blocksListSort = state.blockSort;
    blocksListKey = key;
    const prevTop = ul.scrollTop;

    // 列の幅：全角の文字は 1em、数字と小数点は 0.6em として、最も長いものに合わせる（行ごとの grid で、列がそろうように）
    const width = (t) => Array.from(t).reduce((a, c) => a + (/[0-9.]/.test(c) ? 0.6 : 1), 0);
    const nameW = d3.max(b.rows, (r) => width(r.name));
    const shown = b.rows.filter((r) => r.kind === 'pop');
    const valW = d3.max(b.rows.filter((r) => r.valid), (r) => width(fmtBlockValue(r))) || 1;
    const rankW = width(String(d3.max(shown, (r) => r.rank || 0) || 0));
    ul.style.setProperty('--br-name-w', (nameW + 0.3).toFixed(1) + 'em');
    ul.style.setProperty('--br-val-w', (valW + 0.3).toFixed(1) + 'em');
    ul.style.setProperty('--br-rank-w', (rankW + 0.3).toFixed(1) + 'em');

    const pct = (v) => (b.axisMax > 0 ? Math.min(100, 100 * v / b.axisMax) : 0).toFixed(2) + '%';
    const frag = document.createDocumentFragment();
    const addGroup = (text) => {
      const gl = el('li', 'block-group', text);
      gl.setAttribute('role', 'presentation');
      frag.appendChild(gl);
    };
    const addRow = (i) => {
      const r = b.rows[i];
      const li = el('li');
      const btn = el('button', 'block-row');
      btn.type = 'button';
      btn.dataset.key = r.key;
      btn.dataset.index = String(i);
      btn.setAttribute('aria-label', (r.kind === 'pop' ? r.rank + '位' : '順位なし') + ' ' + r.name + ' ' +
        (r.valid ? '中央値 ' + fmtMedian(r.median) + '（最小 ' + r.min + '〜最大 ' + r.max + '）' : BLOCK_NA_TEXT) + '。選ぶと主観視点に移ります');
      if (!r.valid) btn.classList.add('is-na');
      if (r.kind === 'nopop') btn.classList.add('is-nopop');
      if (i === cur) { btn.classList.add('is-current'); btn.setAttribute('aria-current', 'true'); }

      const rank = el('span', 'br-rank', r.kind === 'pop' ? String(r.rank) : '–');
      if (r.kind === 'pop') rank.title = '人が住む町丁目の中での、届く施設が多い順の順位';
      const name = el('span', 'br-name');
      name.appendChild(el('span', 'br-name-text', r.name));
      if (i === cur) name.appendChild(el('span', 'br-badge', 'いまの地点'));
      btn.append(rank, name);
      if (r.valid) {
        const track = el('span', 'br-track');
        track.setAttribute('aria-hidden', 'true');
        const bar = el('span', 'br-bar');
        bar.style.width = pct(r.median);
        const range = el('span', 'br-range');
        range.style.left = pct(r.min);
        range.style.width = pct(r.max - r.min);
        track.append(bar, range);
        btn.append(track, el('span', 'br-val', fmtBlockValue(r)));
      } else {
        btn.append(el('span', 'br-val br-na', BLOCK_NA_TEXT));
      }
      li.appendChild(btn);
      frag.appendChild(li);
    };
    b.orders[state.blockSort].forEach(addRow);
    // 人が住む町丁目のあとに、人口 0 の町丁目（blocks.geojson の順。並びの切り替えの影響を受けない）、計算できない町丁目
    if (b.orders.nopop.length) {
      addGroup('人口 0 の町丁目（' + fmt(b.orders.nopop.length) + '）');
      b.orders.nopop.forEach(addRow);
    }
    if (b.orders.na.length) {
      addGroup('計算できない町丁目（' + fmt(b.orders.na.length) + '）');
      b.orders.na.forEach(addRow);
    }
    ul.replaceChildren(frag);

    // スクロール：この視点に入ったとき・並びを切り替えたときは、いまの地点の行を枠の中央へ（地点がなければ先頭へ）。
    // ほかの条件が変わったときは、スクロール位置を保ち、いまの地点の行が枠の外に出ていたら見える位置まで動かす
    const row = cur >= 0 ? ul.querySelector('.block-row.is-current') : null;
    if (entering || sortChanged) {
      ul.scrollTop = 0;
      if (row) scrollRowIntoView(row, true);
    } else {
      ul.scrollTop = prevTop;
      if (row) scrollRowIntoView(row, false);
    }
  }


  // --- 町丁目の比較：チャート（地図の場所に、地図の代わりに出す）---
  // 横に町丁目を1つずつ並べ、縦軸は届く施設数（0 から全町丁目の「最大」の最大値まで）。町丁目ごとに、最小〜最大を縦の線、中央値を点で描く。
  // 並び・値・色の段階は computeBlocks() の結果をそのまま使う（地図と一覧と同じ判定。ここで判定し直さない）。
  // chartInfo：{order, labeled, yMax, cw, left, pitch, cols, fixed（名前を置けない場所）, items・picks（ずっと出している名前とその位置）, root, hl, hoverLayer, ...}
  //   cols[k] = {i（町丁目の添字）, key, r（computeBlocks の行）, k, x（列の中心）, top（印の上端の y）, nopop, g（列の <g class="bc-col">）}、左から右へ

  function removeBlocksChart() {
    if (chartSvg) chartSvg.remove();
    chartSvg = null;
    chartInfo = null;
  }

  function clearChartHover() {
    if (!chartInfo) return;
    chartInfo.root.selectAll('.bc-col.is-hover').classed('is-hover', false);
    chartInfo.hl.attr('display', 'none');
    chartInfo.hoverLayer.selectAll('*').remove();
    if (chartInfo.moved) {          // 重ねた名前のために動かした、ずっと出している名前を、元の位置に戻す
      chartInfo.items.forEach((it, k) => placeChartLabel(it, chartInfo.picks[k]));
      chartInfo.moved = false;
    }
  }

  // 地図の場所に出すもの：チャートのときは図（比較する値がないときは、図の代わりに案内）、地図のときは何も足さない
  function renderBlocksDisplay() {
    const msg = $('blocks-chart-msg');
    if (!(state.view === 'blocks' && state.blockDisplay === 'chart')) {
      removeBlocksChart();
      msg.hidden = true;
      return;
    }
    const b = computeBlocks();
    const notice = blocksNotice(b);
    if (notice) {
      removeBlocksChart();
      msg.textContent = notice.text;
      msg.className = 'chart-msg' + (notice.cls ? ' ' + notice.cls : '');
      msg.hidden = false;
      return;
    }
    msg.hidden = true;
    drawBlocksChart(b);
  }

  const rectsHit = (a, b, pad) => a.x < b.x + b.w + pad && b.x < a.x + a.w + pad && a.y < b.y + b.h + pad && b.y < a.y + a.h + pad;

  // 線分 sg（引き出し線）が、矩形 r（のまわり pad）に入るか
  function segHitsRect(sg, r, pad) {
    const xa = r.x - pad, ya = r.y - pad, xb = r.x + r.w + pad, yb = r.y + r.h + pad;
    const dx = sg.x2 - sg.x1, dy = sg.y2 - sg.y1;
    let t0 = 0, t1 = 1;
    for (const [p, q] of [[-dx, sg.x1 - xa], [dx, xb - sg.x1], [-dy, sg.y1 - ya], [dy, yb - sg.y1]]) {
      if (p === 0) { if (q < 0) return false; continue; }
      const t = q / p;
      if (p < 0) { if (t > t1) return false; if (t > t0) t0 = t; } else { if (t < t0) return false; if (t < t1) t1 = t; }
    }
    return true;
  }

  // 置き場所 a（{box, seg}。box = 名前の矩形、seg = 引き出し線または null）と b が重なるか
  const labelsHit = (a, b) => rectsHit(a.box, b.box, 3) || (a.seg && segHitsRect(a.seg, b.box, 2)) || (b.seg && segHitsRect(b.seg, a.box, 2));

  // 町丁目名の置き場所の候補（ほかの名前を考えない）。名前は、その横の範囲にある印のどれよりも上に置く（印と重ねない）。
  // 名前が列の真上から左右にずれたとき、上に上がったときは、名前の下の縁から列の印の上端まで、引き出し線（seg）を引く。
  // 軸の名前・人口 0 のまとまりなどの置けない場所（obstacles）と重なる位置は除く。列の真上からのずれと、引き出し線が短い順に並べて返す
  function labelCandidates(col, w, obstacles) {
    const info = chartInfo, H = CHART_LABEL_H;
    const mid = col.x - w / 2;
    const lo = Math.max(info.left - 2, col.x - w - 40), hi = Math.max(info.left - 2, Math.min(info.cw - 2 - w, col.x + 40));
    const clampX = (v) => Math.min(Math.max(v, lo), hi);
    const xs = [clampX(mid)];
    for (let x0 = clampX(lo); x0 < hi + 3; x0 += 3) xs.push(clampX(x0));
    const out = [];
    const obs = col.nopop ? obstacles.filter((q) => !q.band) : obstacles;
    for (const x0 of xs) {
      // この横の範囲（x0〜x0+w）にある、すべての列の印の上端のうち、いちばん上
      let minTop = col.top;      // 名前は、その町丁目自身の印よりも上（横にずれて、自分の列が範囲の外になっても）
      for (const c of info.cols) if (c.x >= x0 - info.pitch / 2 && c.x <= x0 + w + info.pitch / 2 && c.top < minTop) minTop = c.top;
      // 縦の位置：すぐ上（up = 0）、その上の行（up = 1）、図の上の余白の行（どの印よりも上。長い引き出し線になる）
      const bottoms = [];
      for (let up = 0; up < info.rows; up++) bottoms.push({ bottom: minTop - 6 - up * (H + 3), up });
      for (let row = 0; row < info.rows; row++) bottoms.push({ bottom: Math.min(info.plotTop - 6 - row * (H + 3), minTop - 6), up: row + 1 });
      for (const { bottom, up } of bottoms) {
        const y0 = bottom - H;
        if (y0 < 2) continue;
        const covers = col.x >= x0 + 2 && col.x <= x0 + w - 2;
        const leader = !covers || col.top - bottom > 7;
        const px = Math.min(Math.max(col.x, x0 + 4), x0 + w - 4);
        const cand = { x0, y0, bottom, up, box: { x: x0, y: y0, w, h: H }, seg: leader ? { x1: px, y1: bottom, x2: col.x, y2: col.top - 1 } : null };
        if (obs.some((q) => labelsHit(cand, q))) continue;
        cand.cost = Math.abs(x0 - mid) * (covers ? 1 : 2) + up * 40 + (leader ? (col.top - bottom) * 1.2 + (px !== col.x ? 30 + Math.abs(px - col.x) * 2 : 0) : 0);
        out.push(cand);
      }
    }
    return out.sort((a, b) => a.cost - b.cost).slice(0, 240);
  }

  // 列の真上に置けないときの置き場所（図が極端に小さいなど、候補が1つもないとき）
  function fallbackLabelPos(col, w) {
    const info = chartInfo, H = CHART_LABEL_H;
    const x0 = Math.min(Math.max(col.x - w / 2, info.left - 2), info.cw - 2 - w), bottom = col.top - 6, y0 = Math.max(2, bottom - H);
    return { x0, y0, bottom, up: 0, cost: 0, failed: true, box: { x: x0, y: y0, w, h: H }, seg: null };
  }

  // 複数の名前を、互いに重ならないように（引き出し線も含めて）置く。合計の cost がいちばん小さい組み合わせ。なければ null。
  // 候補の少ない名前から順に決め、まだ決めていない名前に置ける候補が残らない選び方は、先に除く
  function chooseLabelPositions(items, obstacles) {
    const cands = items.map((it) => labelCandidates(it.col, it.w, obstacles));
    if (cands.some((c) => !c.length)) return null;
    const n = items.length;
    const order = items.map((_, i) => i).sort((a, b) => cands[a].length - cands[b].length);
    let best = null, nodes = 0;
    const chosen = [], picked = new Array(n);
    (function dfs(k, cost) {
      if (k === n) { best = { cost, picks: picked.slice() }; return; }
      const i = order[k];
      for (const c of cands[i]) {
        if (best && cost + c.cost >= best.cost) break;
        if (++nodes > 100000) return;          // 探索が長引くときは打ち切る（そこまでに見つけた最良の組み合わせ、なければ置けなかったとして扱う）
        if (chosen.some((p) => labelsHit(p, c))) continue;
        let dead = false;
        for (let kk = k + 1; kk < n && !dead; kk++) {
          dead = !cands[order[kk]].some((z) => !labelsHit(z, c) && chosen.every((p) => !labelsHit(p, z)));
        }
        if (dead) continue;
        chosen.push(c);
        picked[i] = c;
        dfs(k + 1, cost + c.cost);
        chosen.pop();
      }
    })(0, 0);
    return best ? best.picks : null;
  }

  // 町丁目名の文字を作って、幅を測る（位置は placeChartLabel で決める）
  function makeChartLabel(parent, col, text, cls) {
    const g = parent.append('g').attr('class', 'bc-label ' + cls).attr('data-key', col.key);
    const t = g.append('text').attr('class', 'bc-name').text(text);
    return { col, g, t, w: Math.ceil(t.node().getComputedTextLength()) + 2 };
  }

  function placeChartLabel(it, pos) {
    it.g.selectAll('.bc-leader').remove();
    if (pos.seg) it.g.insert('line', 'text').attr('class', 'bc-leader').attr('x1', pos.seg.x1).attr('y1', pos.seg.y1).attr('x2', pos.seg.x2).attr('y2', pos.seg.y2);
    it.t.attr('x', pos.x0 + 1).attr('y', pos.y0 + CHART_LABEL_H - 5);
  }

  // 一覧の行・図の印にカーソルを重ねた（フォーカスした）とき：図の同じ印を強調する。withName は、その町丁目名を印の上に出す（すでに出している名前は重ねない）。
  // 名前は、ずっと出している名前と合わせて置き直す（同じ場所に集まるときは、ずっと出している名前が左右にずれたり、1行上がったりする。カーソルを外すと元に戻る）
  function chartHover(idx, withName) {
    const info = chartInfo, col = info.colByIndex.get(idx);
    if (!col) return;
    col.g.classed('is-hover', true);
    info.hl.attr('x', col.x - info.hlW / 2).attr('width', info.hlW).attr('display', null);
    if (withName && !info.labeled.includes(col.key)) {
      const it = makeChartLabel(info.hoverLayer, col, col.r.name, 'is-hover');
      const joint = chooseLabelPositions([it].concat(info.items), info.fixed);
      if (joint) {
        placeChartLabel(it, joint[0]);
        info.items.forEach((x, k) => placeChartLabel(x, joint[k + 1]));
        info.moved = true;
      } else {
        placeChartLabel(it, labelCandidates(col, it.w, info.fixed.concat(info.picks))[0] || fallbackLabelPos(col, it.w));
      }
    }
  }

  function drawBlocksChart(b) {
    const rows = CHART_LABEL_ROWS;
    removeBlocksChart();
    const rect = mapEl.getBoundingClientRect();
    const cw = Math.max(1, Math.round(rect.width)), chh = Math.max(1, Math.round(rect.height));
    const F = CHART_FONT_PX;

    // 並びは一覧と同じ（人が住む町丁目は state.blockSort の順、そのあとに間を空けて人口 0 の町丁目。計算できない町丁目は描かない）
    const living = b.orders[state.blockSort];
    const nopop = b.orders.nopop.filter((i) => b.rows[i].valid);
    const order = living.concat(nopop);
    const yMax = b.axisMax;
    const scaleMax = Math.max(1, yMax);

    const plotTop = CHART_TOP_PX + rows * (CHART_LABEL_H + 3) + 4;
    const plotH = Math.max(60, chh - plotTop - CHART_BOTTOM_PX);
    const plotBottom = plotTop + plotH;
    const y = d3.scaleLinear().domain([0, scaleMax]).range([plotBottom, plotTop]);
    // 目盛りは整数（届く施設数は整数。最大が小さいときは 1 件刻み）
    const tickStep = Math.max(1, d3.tickIncrement(0, scaleMax, Math.max(3, Math.min(8, Math.floor(plotH / 48)))));
    const ticks = d3.range(0, scaleMax + 1e-9, tickStep);
    const left = Math.round(String(ticks[ticks.length - 1]).length * F * 0.6 + 16);
    const gap = living.length && nopop.length ? CHART_GAP_PX : 0;
    const pitch = (cw - left - CHART_RIGHT_PX - gap) / Math.max(1, order.length);
    const xOf = (k) => left + (k + 0.5) * pitch + (k >= living.length ? gap : 0);
    // 印の太さ：列の間隔に合わせる（間隔が広いほど太く）。線は 1.5px 以上で、隣と重ならない。点は、白い縁取り（1px）を含む直径を、
    // 間隔 + 0.3px（塗りの部分は隣と重ならない）、4.5px 以上 6.5px 以下にする（間隔が 4.5px 未満の幅では、点は隣と重なるが、並びの曲線として読める）
    const dotD = Math.max(4.5, Math.min(6.5, pitch + 0.3));
    const lineW = pitch >= 4.5 ? 2 : 1.5;
    const sw0 = dotD >= 5.5 ? 1.5 : 1.2;       // 1段目の点の縁取り
    const hlW = Math.max(pitch, 8);

    const cur = currentBlockIndex();
    const cols = order.map((i, k) => {
      const r = b.rows[i];
      return { i, key: r.key, r, k, x: xOf(k), top: y(r.max) - Math.max(dotD / 2, 1), nopop: k >= living.length };
    });
    const colByIndex = new Map(cols.map((c) => [c.i, c]));

    const root = d3.select(mapEl).insert('svg', '#tooltip')
      .attr('id', 'blocks-chart').attr('class', 'blocks-chart').attr('role', 'img')
      .attr('viewBox', '0 0 ' + cw + ' ' + chh)
      .style('--bc-line-w', lineW + 'px').style('--bc-sw0', sw0 + 'px');
    chartSvg = root;

    // 名前を書く町丁目：いちばん多い町丁目、人が住む町丁目のうちいちばん少ない町丁目（同じ値のときは並びの端のもの）、地点が選ばれているときはその地点の町丁目
    const desc = state.blockSort === 'desc';
    const most = living.length ? (desc ? living[0] : living[living.length - 1]) : -1;
    const least = living.length ? (desc ? living[living.length - 1] : living[0]) : -1;
    const hereIdx = colByIndex.has(cur) ? cur : -1;
    const labeledIdx = Array.from(new Set([most, least, hereIdx].filter((i) => i >= 0))).sort((a, c) => colByIndex.get(a).k - colByIndex.get(c).k);

    const first = living.length ? b.rows[most] : null, last = living.length ? b.rows[least] : null;
    root.attr('aria-label', '町丁目ごとの、' + WORDS.verb + state.minutes + '分で届く施設数。人が住む ' + living.length + ' 町丁目を' +
      (desc ? '多い順' : '少ない順') + 'に左から並べ、点が町内の中央値、線が最小から最大です。' +
      (first ? 'いちばん多いのは ' + first.name + '（中央値 ' + fmtMedian(first.median) + '）、いちばん少ないのは ' + last.name + '（中央値 ' + fmtMedian(last.median) + '）。' : '') +
      (nopop.length ? '右端に、人口 0 の ' + nopop.length + ' 町丁目をまとめています。' : '') +
      (hereIdx >= 0 ? 'いまの地点は ' + b.rows[hereIdx].name + '。' : ''));

    // 目盛りの線と数値（15px 以上）、横軸の線
    const gGrid = root.append('g').attr('class', 'bc-axes');
    for (const t of ticks) {
      gGrid.append('line').attr('class', 'bc-grid').attr('x1', left).attr('x2', cw - CHART_RIGHT_PX).attr('y1', y(t)).attr('y2', y(t));
      gGrid.append('text').attr('class', 'bc-tick').attr('x', left - 7).attr('y', y(t)).attr('dy', '0.35em').text(t);
    }
    gGrid.append('line').attr('class', 'bc-baseline').attr('x1', left).attr('x2', cw - CHART_RIGHT_PX).attr('y1', plotBottom).attr('y2', plotBottom);

    // 人口 0 のまとまり：灰色の地、横軸の下にかっこと「人口 0」
    let nopopX0 = 0, nopopX1 = 0;
    if (nopop.length) {
      nopopX0 = xOf(living.length) - pitch / 2 - 3;
      nopopX1 = xOf(order.length - 1) + pitch / 2 + 3;
      root.append('rect').attr('class', 'bc-nopop-bg').attr('x', nopopX0).attr('y', plotTop).attr('width', nopopX1 - nopopX0).attr('height', plotH);
      root.append('path').attr('class', 'bc-bracket')
        .attr('d', 'M' + nopopX0 + ',' + (plotBottom + 3) + 'V' + (plotBottom + 8) + 'H' + nopopX1 + 'V' + (plotBottom + 3));
    }

    // 強調の地（1枚だけ。カーソルを重ねた印の後ろに動かす）と、地点の町丁目の青い縦の帯
    const hl = root.append('rect').attr('class', 'bc-hl').attr('y', plotTop).attr('height', plotH).attr('display', 'none');
    if (hereIdx >= 0) {
      const c = colByIndex.get(hereIdx), hw = Math.max(pitch, 10);
      root.append('rect').attr('class', 'bc-here').attr('data-key', c.key)
        .attr('x', c.x - hw / 2).attr('y', plotTop).attr('width', hw).attr('height', plotH);
    }

    // 町丁目ごとの印：最小〜最大の線（.bc-range）と中央値の点（.bc-dot）。列の高さいっぱいが、カーソルに反応する範囲（.bc-hit）
    const gCols = root.append('g').attr('class', 'bc-cols');
    const colSel = gCols.selectAll('g.bc-col').data(cols).join('g')
      .attr('class', (c) => 'bc-col' + (c.nopop ? ' is-nopop' : '') + (c.i === hereIdx ? ' is-current' : ''))
      .attr('data-key', (c) => c.key)
      .attr('data-index', (c) => c.i)
      .on('pointerenter', (event, c) => {
        showTooltip(event, c.r.name, blockTooltipText(c.i));        // 地図のときと同じ内容
        highlightBlock(c.i);                                         // 図の印と一覧の同じ行を強調（一覧はスクロールしない）
      })
      .on('pointermove', (event) => moveTooltip(event))
      .on('pointerleave', () => { if (!tooltipPinned) hideTooltip(); highlightBlock(null); })
      .on('click', (event, c) => selectBlock(c.i));
    colSel.each(function (c) {
      const g = d3.select(this);
      c.g = g;
      g.append('rect').attr('class', 'bc-hit').attr('x', c.x - pitch / 2).attr('y', plotTop).attr('width', pitch).attr('height', plotH);
      g.append('line').attr('class', 'bc-range').attr('x1', c.x).attr('x2', c.x).attr('y1', y(c.r.max)).attr('y2', y(c.r.min));
      const rr = c.nopop ? dotD / 2 - 0.5 : (c.r.level === 0 ? dotD / 2 - sw0 / 2 : dotD / 2 - 0.5);
      g.append('circle').attr('class', 'bc-dot' + (c.nopop ? ' is-nopop' : ' choro-' + c.r.level)).attr('cx', c.x).attr('cy', y(c.r.median)).attr('r', rr);
    });

    chartInfo = {
      order: order.map((i) => b.rows[i].key), labeled: labeledIdx.map((i) => b.rows[i].key), yMax,
      cw, left, pitch, hlW, cols, colByIndex, fixed: [], items: [], picks: [], moved: false, rows, plotTop, root, hl,
      hoverLayer: root.append('g').attr('class', 'bc-hover-layer')
    };

    // 軸の名前（図の左上、横書き1行）と、横軸の下の文字（並びの向き、「人口 0」）
    const title = root.append('text').attr('class', 'bc-axis-title').attr('x', 4).attr('y', F + 3).text(CHART_AXIS_TITLE);
    const titleW = Math.ceil(title.node().getComputedTextLength());
    chartInfo.fixed.push({ box: { x: 2, y: 2, w: titleW + 6, h: F + 8 }, seg: null });
    if (nopop.length) chartInfo.fixed.push({ box: { x: nopopX0, y: plotTop, w: nopopX1 - nopopX0, h: plotH }, seg: null, band: true });      // 人口 0 のまとまりの上には、名前を置かない（まとまりの上の余白に置く。人口 0 の町丁目の名前は除く）

    const rowY = plotBottom + 8 + F + 2;
    if (living.length) {
      const dirText = desc ? '← 多い　　少ない →' : '← 少ない　　多い →';
      const dir = root.append('text').attr('class', 'bc-dir').attr('y', rowY).text(dirText);
      const dw = dir.node().getComputedTextLength();
      const cx = left + (living.length * pitch) / 2;
      dir.attr('x', Math.max(left, Math.min(cx - dw / 2, cw - CHART_RIGHT_PX - dw)));
    }
    if (nopop.length) {
      const np = root.append('text').attr('class', 'bc-nopop-text').attr('y', rowY).text(CHART_NOPOP_TEXT);
      const nw = np.node().getComputedTextLength();
      np.attr('x', Math.min((nopopX0 + nopopX1) / 2 - nw / 2, cw - 3 - nw));
    }

    // 町丁目名（印の上）：地点の町丁目、いちばん多い町丁目、いちばん少ない町丁目を、互いに重ならない位置へ（1行で置けなければ、2行にして描き直す）
    const labelLayer = root.append('g').attr('class', 'bc-labels');
    const spec = [];
    if (hereIdx >= 0) spec.push([hereIdx, CHART_HERE_PREFIX + b.rows[hereIdx].name, 'is-here']);
    for (const i of [most, least]) if (i >= 0 && i !== hereIdx && !spec.some((q) => q[0] === i)) spec.push([i, b.rows[i].name, 'is-extreme']);
    const items = spec.map(([i, text, cls]) => makeChartLabel(labelLayer, colByIndex.get(i), text, cls));
    const picks = chooseLabelPositions(items, chartInfo.fixed) || items.map((it) => fallbackLabelPos(it.col, it.w));
    items.forEach((it, k) => placeChartLabel(it, picks[k]));
    Object.assign(chartInfo, { items, picks });
    root.node().appendChild(chartInfo.hoverLayer.node());
  }

  function buildBlocksControls() {
    $('blocks-sort-desc').addEventListener('click', () => setState({ blockSort: 'desc' }));
    $('blocks-sort-asc').addEventListener('click', () => setState({ blockSort: 'asc' }));
    $('blocks-mode-map').addEventListener('click', () => setState({ blockDisplay: 'map' }));
    $('blocks-mode-chart').addEventListener('click', () => setState({ blockDisplay: 'chart' }));
    const ul = $('blocks-ul');
    const rowOf = (ev) => (ev.target.closest ? ev.target.closest('.block-row') : null);
    ul.addEventListener('click', (ev) => {
      const row = rowOf(ev);
      if (row) selectBlock(+row.dataset.index, ev.detail === 0);     // detail 0 = Enter・Space によるクリック
    });
    // 行にカーソルを重ねる・フォーカスすると、地図の同じ町丁目を強調する
    ul.addEventListener('mouseover', (ev) => {
      const row = rowOf(ev);
      if (row && !row.classList.contains('is-hover')) highlightBlock(+row.dataset.index, true);
    });
    ul.addEventListener('mouseout', (ev) => {
      const row = rowOf(ev);
      if (row && !row.contains(ev.relatedTarget)) highlightBlock(null);
    });
    ul.addEventListener('focusin', (ev) => {
      const row = rowOf(ev);
      if (row) highlightBlock(+row.dataset.index, true);
    });
    ul.addEventListener('focusout', (ev) => {
      if (rowOf(ev)) highlightBlock(null);
    });
  }

  // ---------- 7. 入力 ----------

  function buildFilter() {
    const max = d3.max(data.catList, (d) => d.count);
    const li = d3.select('#filter-list').selectAll('li').data(data.catList).join('li');
    const btn = li.append('button')
      .attr('type', 'button')
      .attr('class', 'cat')
      .attr('data-cat', (d) => d.name)
      .on('click', (event, d) => toggleCat(d.name))
      // 大区分は年代と一対一には対応しないので、カーソルを重ねる・キーボードでフォーカスすると、小区分と件数を出す
      .on('mouseenter', (event, d) => showPop({ kind: 'cat', el: event.currentTarget, name: d.name }))
      .on('mouseleave', (event) => { if (popOwner && popOwner.el === event.currentTarget) hidePop(); })
      .on('focus', (event, d) => {
        if (event.currentTarget.matches(':focus-visible')) showPop({ kind: 'cat', el: event.currentTarget, name: d.name });
      })
      .on('blur', (event) => { if (popOwner && popOwner.el === event.currentTarget) hidePop(); });
    btn.append('span').attr('class', 'swatch').attr('aria-hidden', 'true');
    btn.append('span').attr('class', 'name').text((d) => d.name);
    btn.append('span').attr('class', 'track').attr('aria-hidden', 'true')
      .append('span').attr('class', 'bar')
      .style('width', (d) => (100 * d.count / max).toFixed(2) + '%');
    btn.append('span').attr('class', 'count').text((d) => fmt(d.count))
      .attr('aria-label', (d) => d.count + '件');
    // 俯瞰視点の名前の欄：いちばん長い名前（神山町の「役場・公民館・集会所」）が横棒に重ならない幅にする。
    // 既定の幅（CSS の 6.2em。幅 800px 未満は 5.8em）に収まるとき（江東区の名前は5文字まで）は変えない
    const longest = d3.max(data.catList, (d) => d.name.length) || 0;
    if (longest > 5) $('filter-list').style.setProperty('--cat-name-w', (longest + 0.2) + 'em');
  }

  function buildSubjectiveControls() {
    d3.select('#subj-presets').selectAll('button').data(data.presets).join('button')
      .attr('type', 'button')
      .text((d) => d.name)
      .on('click', (event, d) => setPoint({ lon: d.lon, lat: d.lat, preset: d.name }));

    if (city.blockSelect !== false) buildBlockSelect();     // 区域のドロップダウン（神山町は出さない：大字が5つで面積が広く、代表点が山の中になるため）

    // 手段の切り替え（travels が2つ以上のときだけ。分数の前。ボタンは travels の順で、文字は label）
    if (TRAVELS.length > 1) {
      d3.select('#subj-mode-btns').selectAll('button').data(TRAVELS).join('button')
        .attr('type', 'button')
        .attr('id', (d) => 'mode-' + d.mode)
        .attr('aria-pressed', (d) => String(d.mode === state.mode))
        .text((d) => d.label)
        .on('click', (event, d) => setState({ mode: d.mode }));
      $('subj-mode').hidden = false;
    }
    buildMinuteButtons();
    buildCompare();
    buildCityNotes();
  }

  // 分数のボタン（いまの手段の minutes）。手段を変えたときにも作り直す
  function buildMinuteButtons() {
    d3.select('#subj-minute-btns').selectAll('button').data(MINUTE_CHOICES, (d) => d).join('button')
      .attr('type', 'button')
      .text((d) => d + '分')
      .on('click', (event, d) => setState({ minutes: d }));
  }

  // データの注意（city.json の notes）：俯瞰視点は大区分の一覧の下に常に出す（#city-notes-list）、主観視点はパネルの最後の折りたたみ（#city-notes）。
  // notes がない自治体（江東区）では、どちらも作らない
  function buildCityNotes() {
    if (!CITY_NOTES.length) return;
    const list = () => {
      const ul = el('ul', 'citynotes-ul');
      for (const t of CITY_NOTES) ul.appendChild(el('li', null, t));
      return ul;
    };
    $('city-notes-list').replaceChildren(el('h2', null, 'このデータの注意'), list());
    const body = list();
    body.classList.add('fold-body');
    const fold = $('city-notes');
    fold.replaceChildren(el('summary', null, 'このデータの注意（' + CITY_NOTES.length + '）'), body);
    // 開いたら、文が見えるところまでパネル（幅 800px 未満はページ）をスクロールする（パネルの最後にあるので、開いた中身が下に隠れないように）
    fold.addEventListener('toggle', () => {
      if (fold.open && !fold.hidden) fold.scrollIntoView({ block: 'nearest', behavior: 'auto' });
    });
  }

  function renderCityNotes() {
    const has = CITY_NOTES.length > 0;
    $('city-notes-list').hidden = !(has && state.view === 'overview');
    $('city-notes').hidden = !(has && state.view === 'subjective');
  }

  // 町丁目のドロップダウン：先頭は「町丁目から選ぶ」、続いて全町丁目を blocks.geojson の順に。
  // 同じ町名の町丁目は町名でまとめる（optgroup。町丁目が1つだけの町名はまとめない）。
  // 用意した地点のボタンと同じ扱い：選ぶと、その町丁目の代表点（cx, cy）が地点になる
  function buildBlockSelect() {
    const sel = document.createElement('select');
    sel.id = 'subj-block';
    sel.setAttribute('aria-label', '町丁目から選ぶ');
    const first = document.createElement('option');
    first.value = '';
    first.textContent = BLOCK_PROMPT;
    sel.appendChild(first);
    const option = (b) => {
      const o = document.createElement('option');
      o.value = b.name;
      o.textContent = b.name;
      return o;
    };
    for (const [town, blocks] of d3.group(data.blockList, (b) => b.town)) {
      if (blocks.length === 1) {
        sel.appendChild(option(blocks[0]));
      } else {
        const g = document.createElement('optgroup');
        g.label = town;
        for (const b of blocks) g.appendChild(option(b));
        sel.appendChild(g);
      }
    }
    sel.addEventListener('change', () => {
      const b = data.blockList.find((x) => x.name === sel.value);
      if (b) setPoint({ lon: b.lon, lat: b.lat, preset: b.name });
    });
    $('subj-presets').appendChild(sel);
  }

  // いまの地点が町丁目の代表点（ボタンまたはドロップダウンで選んだ）ならその町丁目、地図のクリックで選んだ地点なら先頭に戻す
  function syncBlockSelect() {
    const sel = $('subj-block');
    if (!sel) return;
    const name = state.point && state.point.preset;
    const known = !!name && data.blockList.some((b) => b.name === name);
    sel.value = known ? name : '';
    sel.classList.toggle('is-chosen', known);
  }

  function toggleCat(name) {
    const next = new Set(state.cats);
    if (next.has(name)) next.delete(name); else next.add(name);
    setState({ cats: next });
  }

  function setView(view) {
    if (view === 'blocks' && !(city && city.views && city.views.blocks)) return;     // この自治体には町丁目の比較がない
    if (view === 'blocks' && state.view === 'blocks') view = state.blocksFrom;     // 町丁目の比較でもう一度押すと、入る前の視点へ戻る
    if (view !== state.view) setState({ view });
  }

  function setPoint(point, opts) {
    const patch = { point };
    if (opts && opts.switchToSubjective) patch.view = 'subjective';
    setState(patch);
    revealHeadline();
  }

  // 幅 800px 未満では、地点を選んだあと、パネル最上部の見出しの数字が画面に入るまでスクロールする
  function revealHeadline() {
    if (!narrow.matches || state.view !== 'subjective') return;
    $('sec-headline').scrollIntoView({ block: 'nearest', behavior: reducedMotion.matches ? 'auto' : 'smooth' });
  }

  // 「＋」「－」：prefers-reduced-motion のときは即時
  function zoomBy(factor) {
    if (reducedMotion.matches) svg.interrupt().call(zoom.scaleBy, factor);
    else svg.transition().duration(250).call(zoom.scaleBy, factor);
  }

  function bindInputs() {
    document.querySelectorAll('.switch button, .aux-view').forEach((b) => {
      b.addEventListener('click', () => setView(b.dataset.view));
    });

    // タブ：クリックで切り替え。左右の矢印キー（と Home・End）で隣のタブへ移り、そのタブを選ぶ（フォーカスも移す）
    for (const key of PANEL_TABS) {
      $('ptab-' + key).addEventListener('click', () => { if (state.panelTab !== key) setState({ panelTab: key }); });
    }
    $('panel-tabs').addEventListener('keydown', (event) => {
      const i = PANEL_TABS.indexOf(state.panelTab);
      let j = -1;
      if (event.key === 'ArrowRight') j = (i + 1) % PANEL_TABS.length;
      else if (event.key === 'ArrowLeft') j = (i - 1 + PANEL_TABS.length) % PANEL_TABS.length;
      else if (event.key === 'Home') j = 0;
      else if (event.key === 'End') j = PANEL_TABS.length - 1;
      if (j < 0) return;
      event.preventDefault();
      if (j !== i) setState({ panelTab: PANEL_TABS[j] });
      $('ptab-' + PANEL_TABS[j]).focus();
    });

    $('cat-all').addEventListener('click', () => setState({ cats: new Set(data.catList.map((c) => c.name)) }));
    $('cat-none').addEventListener('click', () => setState({ cats: new Set() }));

    // ヒントは Esc で消せる。スクロール（パネルでもページ全体でも）でも消す（置いた位置からずれるため）
    window.addEventListener('scroll', () => { if (popOwner && scrollSig() !== popSig) hidePop(); }, true);

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && popOwner) { hidePop(); return; }
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      const t = event.target;
      if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
      if (event.key === '1') setView('overview');
      else if (event.key === '2') setView('subjective');
      else if (event.key === '3') setView('blocks');      // 町丁目の比較に入る。町丁目の比較の中でもう一度押すと戻る
      else if (!event.repeat && (event.key === 'l' || event.key === 'L' || event.code === 'KeyL')) setState({ labels: !state.labels });
    });

    // 地図のクリック：その地点を選ぶ（俯瞰視点なら主観視点に切り替える）。
    // 施設の点のクリックは、点の側で止める（地点は動かさない）
    svg.on('click', (event) => {
      if (event.defaultPrevented) return;
      if (state.view === 'blocks') {
        // 町丁目の比較：クリックした町丁目の代表点の主観視点へ。どの町丁目にも入らない場所では何もしない
        const hit = event.target && event.target.closest ? event.target.closest('path.chome') : null;
        if (hit && hit.__data__) selectBlock(blockIndexByKey.get(hit.__data__.properties.key));
        return;
      }
      const [x, y] = d3.pointer(event, gZoom.node());
      const ll = projection.invert([x, y]);
      if (!ll || !isFinite(ll[0]) || !isFinite(ll[1])) return;
      clearHover();
      setPoint({ lon: ll[0], lat: ll[1], preset: null }, { switchToSubjective: true });
    });

    narrow.addEventListener('change', placeBlocksLegend);       // 町丁目の比較の凡例：幅 800px の境で、地図の上と地図の下を入れ替える
    $('zoom-in').addEventListener('click', () => zoomBy(1.6));
    $('zoom-out').addEventListener('click', () => zoomBy(1 / 1.6));
    $('zoom-reset').addEventListener('click', () => applyCamera(true));   // 俯瞰：区全体、主観：地点と円が収まる表示
    $('labels-toggle').addEventListener('click', () => setState({ labels: !state.labels }));

    let resizeTimer = null;
    new ResizeObserver(() => {
      if (!loaded) return;
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(onResize, 60);
    }).observe(mapEl);
  }

  function onResize() {
    if (!syncLayout()) return;
    applyCamera(false);
    render();                // 主観視点の道・円・点は、投影が変わったので描き直す
  }

  // ---------- 8. 起動 ----------

  function start() {
    bindInputs();
    // cities.json → 選んだ自治体の city.json → その自治体のデータ
    loadJSON(CITIES_URL).then((cities) => {
      const id = pickCityId(cities);
      return loadJSON(dataUrl(id, 'city')).then((cfg) => applyCity(cfg, id, cities));
    }).then(load).then(() => {
      buildMap();
      buildFilter();
      buildSubjectiveControls();
      buildBlocksControls();
      layout();
      loaded = true;
      drawGeometry();
      $('map-status').textContent = '';
      render();
      afterDataLoaded();
    }).catch((err) => {
      const s = $('map-status');
      s.textContent = 'データを読み込めませんでした（' + err.message + '）。';
      s.classList.add('is-error');
      console.error(err);
    });
  }

  // 外から使う入口（確認スクリプトなど）
  window.KotoApp = {
    state, data, layers, setState, render, setPoint, getFacilityMask, walk, computeSubjective,
    computeBlocks,
    blockChart: () => (chartInfo ? { order: chartInfo.order.slice(), labeled: chartInfo.labeled.slice(), yMax: chartInfo.yMax } : null),    // いま描いている図の内容（地図のとき・図の代わりに案内を出しているときは null）
    blockStats: () => { const b = computeBlocks(); return b ? b.stats : null; },    // いまの条件での町丁目ごとの {n, min, median, max}（計算前は null）
    getProjection: () => projection,
    getK: () => transform.k,
    getTransform: () => transform,
    placeStats,
    applyCamera,
    // 手段ごとの計算の状況（確認用）：{mode: {graph: 作ったか, graphMs: グラフと施設の結びつけを作った時間, gridStatus, gridMs: 全体との比較の計算の時間}}
    travelStats: () => Object.fromEntries(TRAVELS.map((tr) => {
      const r = travelRec(tr.mode);
      return [tr.mode, { graph: !!r.graph, graphMs: r.graphMs, gridStatus: r.gridStatus, gridMs: r.gridMs }];
    })),
    get city() { return city; },
    get constants() { return { M_PER_DEG_LON, M_PER_DEG_LAT, SPEED_M_PER_MIN, TRAVEL_MODE, COST_PER_MIN, CIRCLE_M_PER_MIN, MESH }; }
  };

  start();
})();
