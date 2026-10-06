/** 坦克机器人课件 — 资源在 public/tank/resource，脚本 @图.png 会映射到实际 jpg/png */

export const TANK_DIR = "/tank/resource";

const FILES = new Set([
  "1.jpg", "2.jpg", "3.png", "4.jpg", "5.jpg", "6.jpg", "7.jpg", "8.jpg", "9.jpg",
  "导入.jpg", "整理零件.png", "点赞.png",
]);

export function tankMediaUrl(tag: string): string {
  const raw = tag.replace(/^@/, "").trim();
  const stem = raw.replace(/\.(png|jpg|jpeg)$/i, "");
  const pick = [`${stem}.png`, `${stem}.jpg`, raw].find((n) => FILES.has(n)) || raw;
  return `${TANK_DIR}/${encodeURIComponent(pick)}`;
}

/** 课堂自动/点选只用这些，不发走路、舞蹈、起身 */
export type ClassroomCue = "swing" | "cheer" | "shake" | "tear" | "default";

export const CUE_LABEL: Record<ClassroomCue, string> = {
  swing: "挥手",
  cheer: "欢呼",
  shake: "握手",
  tear: "擦泪",
  default: "安静/停止",
};

export type TankNode = {
  id: number;
  type: "speech" | "media_speech" | "media_wait";
  phase: string;
  title: string;
  tts?: string;
  media?: string;
  /** 进入本页时发送 */
  robot?: ClassroomCue;
  /** 老师点「搭好了/找齐了」时发送 */
  robotOnComplete?: ClassroomCue;
  wait: number;
  quiz?: { options: string[]; answer: number };
  pickParts?: boolean;
};

export const TANK_NODES: TankNode[] = [
  {
    id: 1, type: "speech", phase: "开场导入", title: "挥手问好",
    tts: "小朋友们大家好，我是你们的好朋友小布米，很高兴见到大家，今天到了机器人课程的时间了。你们猜猜今天我们要搭什么作品呢？让我们一起来看一看吧！",
    robot: "swing", wait: 0,
  },
  {
    id: 2, type: "media_speech", phase: "故事导入", title: "森林小怪兽",
    media: "导入.png",
    tts: "今天森林里来了一群小怪兽，小动物们为了保护自己的家园，纷纷拿起了武器，小朋友们你们知道都有哪些武器么？",
    robot: "tear", wait: 5,
  },
  {
    id: 3, type: "media_speech", phase: "主题揭示", title: "坦克机器人",
    media: "1.png",
    tts: "今天我们要一起搭建一辆重型武器坦克机器人，帮助小动物们保护家园。",
    robot: "cheer", wait: 10,
  },
  {
    id: 4, type: "speech", phase: "观察提问", title: "分成几部分",
    tts: "那么接下来今天来我们一起搭建一辆坦克机器人吧。请你们先想一想应该怎么搭建坦克机器人呢？分为几个部分呢？",
    wait: 5, pickParts: true,
  },
  {
    id: 5, type: "media_speech", phase: "结构讲解", title: "底盘、炮台、大眼睛",
    media: "2.png",
    tts: "你们可太厉害了，坦克机器人主要分成底盘、炮台和大眼睛，三个部分。",
    robot: "cheer", wait: 0,
  },
  {
    id: 6, type: "media_speech", phase: "观察确认", title: "看清楚了吗",
    media: "2.png",
    tts: "小朋友们，你们清楚坦克机器人的各部分了吗？",
    robot: "swing", wait: 5,
  },
  {
    id: 7, type: "speech", phase: "课堂常规", title: "坐好安静",
    tts: "太棒了，现在请小朋友们大眼睛向前看、小手放在膝盖上，小嘴巴保持安静。",
    robot: "default", wait: 0,
  },
  {
    id: 8, type: "speech", phase: "取袋准备", title: "打开零件袋",
    tts: "现在请小朋友们将零件袋子打开，然后把袋子放在桌子上。",
    robot: "swing", wait: 5,
  },
  {
    id: 9, type: "media_wait", phase: "零件盘点", title: "核对零件清单",
    media: "3.png",
    tts: "接下来，请你们根据零件清单，核对搭建坦克机器人所需要的对应零件，有问题的小朋友举手哦！",
    robot: "swing", robotOnComplete: "swing", wait: 500,
  },
  {
    id: 10, type: "speech", phase: "开始搭建", title: "下面开始搭建",
    tts: "小朋友们，下面我们就要开始搭建了。",
    robot: "cheer", wait: 2,
  },
  {
    id: 11, type: "speech", phase: "规则讲解", title: "拿哪个用哪个",
    tts: "一会在搭建的过程中，老师请小朋友拿哪个积木块，小朋友们就把哪个零件拿出来，用不到的零件不可以拿出来放到桌子上。",
    robot: "swing", wait: 2,
  },
  {
    id: 12, type: "speech", phase: "听讲要求", title: "先看后做",
    tts: "搭建的时候请小朋友们先仔细观察小布米是怎样操作的，等小布米讲完小朋友们在动手操作，好不好呀？",
    robot: "shake", wait: 2,
  },
  {
    id: 13, type: "speech", phase: "开启搭建", title: "搭建之旅",
    tts: "小朋友们太棒啦，下面我们开始神奇的搭建之旅吧！",
    robot: "cheer", wait: 0,
  },
  {
    id: 14, type: "media_speech", phase: "底座准备", title: "拿出底座零件",
    media: "4.png",
    tts: "我们先来搭建底座部分，请小朋友们拿出马达、遥控器、两根短轴、两个小齿轮、两个小轮胎。",
    robot: "swing", wait: 10,
  },
  {
    id: 15, type: "media_speech", phase: "底座组装", title: "轴、齿轮和轮胎",
    media: "4.png",
    tts: "把小短轴插在马达上，小轮胎套在小齿轮上，小齿轮套在小短轴上。",
    wait: 8,
  },
  {
    id: 16, type: "media_speech", phase: "底座积木", title: "三个短块扣在马达上",
    media: "5.png",
    tts: "拿三个短块把短块按照图片的样子扣在马达上。",
    robotOnComplete: "cheer", wait: 60,
  },
  {
    id: 17, type: "media_speech", phase: "互锁结构", title: "底座完成",
    media: "6.png",
    tts: "拿两个长块、两个短块，扣在短块的缝隙处，这是互锁结构，可以使搭建的作品更牢固，这样我们的底座部分就完成了。",
    robotOnComplete: "cheer", wait: 60,
  },
  {
    id: 18, type: "media_speech", phase: "炮台导入", title: "搭建炮台",
    media: "7.png",
    tts: "接下来我们搭建炮台的部分。",
    robot: "swing", wait: 3,
  },
  {
    id: 19, type: "media_speech", phase: "炮台积木", title: "短块扣进缝隙",
    media: "7.png",
    tts: "拿两个短块扣在长块和短块的缝隙处。",
    wait: 60,
  },
  {
    id: 20, type: "media_speech", phase: "炮台完成", title: "长块扣上",
    media: "8.png",
    tts: "拿一个长块扣在两个短块上，空出四排凸点，这样我们炮台的部分也完成了。",
    robotOnComplete: "cheer", wait: 60,
  },
  {
    id: 21, type: "media_speech", phase: "大眼睛", title: "装上大眼睛",
    media: "9.png",
    tts: "接下来，我们给坦克机器人装上观察敌人的大眼睛，拿一个方块和一个大眼睛把方块扣在长块的两排凸点上，大眼睛扣在方块上。这样，我们的坦克机器人就搭建完成了。",
    robot: "cheer", wait: 60,
  },
  {
    id: 22, type: "media_speech", phase: "搭建确认", title: "搭出来了吗",
    media: "9.png",
    tts: "小朋友们，你们的坦克机器人都搭建出来了吗？",
    robot: "swing", wait: 2,
  },
  {
    id: 23, type: "media_wait", phase: "试玩操控", title: "守卫森林",
    media: "9.png",
    tts: "搭建完成的小朋友可以打开马达和遥控器的开关，拨动到中间位置试着去操控你的坦克机器人守卫森林吧。",
    robot: "cheer", robotOnComplete: "cheer", wait: 500,
  },
  {
    id: 24, type: "media_speech", phase: "整理指令", title: "零件回家",
    media: "整理零件.png",
    tts: "小朋友们，零件宝宝要回家了。现在让我们一起把零件拆下来，轻轻地送回到袋子里面吧。放好的小朋友请你坐在自己的位置上坐好哦。",
    robot: "swing", wait: 8,
  },
  {
    id: 25, type: "speech", phase: "复习过渡", title: "回顾今天",
    tts: "最后，让我们一起再来回顾一下今天的内容吧。",
    robot: "swing", wait: 0,
  },
  {
    id: 26, type: "media_speech", phase: "知识提问1", title: "作品是什么",
    media: "2.png",
    tts: "我们今天搭建的作品是什么？",
    wait: 5,
    quiz: { options: ["飞机发射器", "坦克机器人", "陪伴机器人"], answer: 1 },
  },
  {
    id: 27, type: "media_speech", phase: "知识提问2", title: "分成哪几部分",
    media: "2.png",
    tts: "坦克机器人分为哪几个部分？",
    wait: 5,
    quiz: { options: ["支架和发射装置", "底盘、炮台和大眼睛", "头、手和脚"], answer: 1 },
  },
  {
    id: 28, type: "media_speech", phase: "知识提问3", title: "用了哪些零件",
    media: "2.png",
    tts: "搭建坦克机器人都用到了哪些零件？",
    wait: 5,
    quiz: { options: ["只有积木块", "马达、遥控器、齿轮、轮胎和积木等", "只要轮胎"], answer: 1 },
  },
  {
    id: 29, type: "media_speech", phase: "表扬反馈", title: "给你们点赞",
    media: "点赞.png",
    tts: "你们回答的太棒了，给你们点赞哦。",
    robot: "cheer", wait: 2,
  },
  {
    id: 30, type: "media_speech", phase: "原理精讲", title: "互锁结构",
    media: "2.png",
    tts: "我们今天搭建了坦克机器人，在搭建过程中用互锁结构让坦克机器人变得更加坚固。",
    robot: "swing", wait: 2,
  },
  {
    id: 31, type: "media_speech", phase: "再次点赞", title: "再给你们点赞",
    media: "点赞.png",
    tts: "你们回答的太棒了，给你们点赞哦。",
    robot: "cheer", wait: 2,
  },
  {
    id: 32, type: "speech", phase: "拓展导入", title: "听听小任务",
    tts: "今天的机器人课程上到这就结束了，我们一起来听听今天的小任务吧。",
    robot: "swing", wait: 3,
  },
  {
    id: 33, type: "speech", phase: "课后小任务", title: "回家分享",
    tts: "请各位小朋友回到家中和爸爸妈妈分享一下今天搭建的作品，我相信你的爸爸妈妈一定会给你竖大拇哥点赞的！",
    robot: "shake", wait: 2,
  },
  {
    id: 34, type: "speech", phase: "告别结束", title: "挥手再见",
    tts: "最后，让我们挥挥小手一起说再见吧！",
    robot: "swing", wait: 0,
  },
];
