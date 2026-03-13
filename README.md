# openclaw-dify-workflow-skill

涓€涓互 Python 瀹炵幇鐨勫伐浣滄祦涓庢櫤鑳戒綋璋冨害椤圭洰锛岃仛鍚堜簡涓ょ被鑳藉姏锛?- Dify 宸ヤ綔娴?瀵硅瘽搴旂敤璋冪敤
- 涓彴鏅鸿兘浣撹皟鐢ㄤ笌寮傛浠诲姟缂栨帓锛堝惈椋炰功娑堟伅鎺ㄩ€侊級

## 椤圭洰浣滅敤

鏈」鐩敤浜庡皢鈥滆Е鍙?-> 璋冨害 -> 鎵ц -> 鐘舵€佽拷韪?-> 缁撴灉瀛樺偍/鎺ㄩ€佲€濅覆鎴愮粺涓€娴佺▼锛屾敮鎸佸悓姝ヤ笌寮傛涓ょ璋冪敤妯″紡銆?
## 鏍稿績鑳藉姏

- 宸ヤ綔娴佸钩鍙板叆鍙ｏ細`WorkflowPlatform`锛坄__init__.py`锛?- 鑺傜偣鎵ц寮曟搸锛氭潯浠躲€佸惊鐜€侀敊璇瓥鐣ャ€丏ify 鑺傜偣锛坄engine/node_engine.py`锛?- Webhook / 瀹氭椂瑙﹀彂锛歚engine/webhook_server.py`
- Dify API 閫傞厤锛歚adapters/dify.py`
- 涓彴鏅鸿兘浣撻€傞厤锛歚adapters/midplatform.py`
- 寮傛浠诲姟绯荤粺锛歚utils/task_manager.py` + `scripts/task_daemon.py` + `scripts/task_worker.py`
- 缁撴灉涓庣姸鎬佺鐞嗭細`storage.py`銆乣status.py`銆乣status_query.py`銆乣progress.py`
- 椋炰功鐩村彂涓庢満鍣ㄤ汉鎺ㄩ€侊細`utils/feishu_sender.py`銆乣bot_pusher.py`

## 鐩綍缁撴瀯

```text
.
鈹溾攢 adapters/         # 澶栭儴骞冲彴閫傞厤灞傦紙Dify / 涓彴锛?鈹溾攢 engine/           # 宸ヤ綔娴佸紩鎿庛€佸嚟璇併€佽Е鍙戝櫒
鈹溾攢 scripts/          # CLI銆佷换鍔″畧鎶よ繘绋嬨€佷换鍔?Worker
鈹溾攢 utils/            # 浠诲姟銆佺瓥鐣ャ€佺粨鏋滃瓨鍌ㄣ€侀涔﹀伐鍏?鈹溾攢 config/           # 閰嶇疆鏂囦欢
鈹溾攢 __init__.py       # WorkflowPlatform 鍏ュ彛
鈹斺攢 docs/             # 椤圭洰鏂囨。
```

## 蹇€熷紑濮?
1. 瀹夎渚濊禆

```bash
pip install -r requirements.txt
```

2. 閰嶇疆鐜鍙橀噺锛堣嚦灏戦厤缃?Dify锛?
```bash
set DIFY_BASE_URL=https://api.dify.ai/v1
set DIFY_API_KEY=your-api-key
```

3. 璋冪敤 CLI锛堢ず渚嬶級

```bash
python scripts/agent.py health
```

## 鏂囨。绱㈠紩

- 妯″潡浣滅敤涓庡叆鍙ｏ細`docs/MODULES.md`
- 鍛藉悕瑙勮寖涓庣害鏉燂細`docs/NAMING.md`



