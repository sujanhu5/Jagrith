import recorded from "./recorded.json";
import saved from "../../../benchmark/results/results.json";
import type { BrakeState, DemoStart, FixReply, Payout, PermitLab, PermitTry, Results, ScanReply } from "../lib/types";

export const demo = recorded.demo as unknown as DemoStart;
export const scan = recorded.scan as unknown as ScanReply;
export const fixed = recorded.fixed as unknown as FixReply;
export const brake = recorded.brake as unknown as BrakeState;
export const payout = recorded.payout as unknown as Payout;
export const cloud = recorded.cloud as unknown as DemoStart;
export const together = recorded.together as unknown as ScanReply;
export const permits = recorded.permits as unknown as PermitLab;
export const cheat = recorded.cheat as unknown as PermitTry;
export const results = saved as unknown as Results;
export const unsafeReport = scan.report;
