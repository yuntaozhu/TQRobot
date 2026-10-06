/**
 * 正式上课时把 COURSE_REQUIRE_STANDING 改成 true：
 * 未站稳不能进探奇课程。
 * 课件调试阶段保持 false，方便不连 BumiServer 也能预览。
 * 舞台剧始终要求站稳。
 * 造梦打印机不强制站稳，方便先测蓝牙打印。
 */
export const COURSE_REQUIRE_STANDING = false;
