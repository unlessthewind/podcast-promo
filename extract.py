#!/usr/bin/env python3
"""
播客公众号文案生成器
输入：逐字稿（txt/md，约3万字）
输出：公众号推送文案
"""

import os
import re
import sys
import json
from pathlib import Path
from typing import List, Dict, Optional

# ============ 配置 ============
CHUNK_SIZE = 2000  # 每块约2000字，用于本地分析
MAX_CHUNKS_FOR_AI = 5  # 最多取5个精华片段给AI

# ============ 文本处理 ============

def read_transcript(filepath: str) -> str:
    """读取逐字稿"""
    with open(filepath, 'r', encoding='utf-8') as f:
        return f.read()

def split_into_chunks(text: str, chunk_size: int = CHUNK_SIZE) -> List[str]:
    """将长文本切分成块，尽量在句子边界切分"""
    chunks = []
    start = 0
    
    while start < len(text):
        end = start + chunk_size
        if end >= len(text):
            chunks.append(text[start:])
            break
        
        # 找最近的句子结束点
        search_text = text[start:end]
        # 优先找段落、然后找句号、问号、感叹号
        for sep in ['\n\n', '。', '？', '！', '\n']:
            last_sep = search_text.rfind(sep)
            if last_sep > chunk_size * 0.7:  # 至少要有70%的内容
                end = start + last_sep + len(sep)
                break
        
        chunks.append(text[start:end].strip())
        start = end
    
    return chunks

def extract_dialogue_snippets(text: str, max_snippets: int = 20) -> List[Dict]:
    """
    从文本中提取对话片段，识别可能的亮点
    返回：[{speaker, content, position, score}, ...]
    """
    snippets = []
    
    # 简单的对话模式识别（根据常见逐字稿格式）
    # 模式1："某某：..." 或 "某某: ..."
    pattern1 = r'([\u4e00-\u9fa5]{1,6}|[A-Za-z\s]+)[：:](.*?)(?=(?:[\u4e00-\u9fa5]{1,6}|[A-Za-z\s]+)[：:]|\Z)'
    
    # 模式2：换行后的说话人
    pattern2 = r'\n\s*([\u4e00-\u9fa5]{1,6}|[A-Za-z\s]+)\s*[：:]\s*(.+?)(?=\n\s*(?:[\u4e00-\u9fa5]{1,6}|[A-Za-z\s]+)\s*[：:]|\Z)'
    
    matches = list(re.finditer(pattern2, text, re.DOTALL))
    
    for i, match in enumerate(matches):
        speaker = match.group(1).strip()
        content = match.group(2).strip()
        
        # 过滤太短的
        if len(content) < 10:
            continue
            
        # 计算"亮点分数"
        score = 0
        
        # 情绪词加分
        emotion_words = ['震惊', '愤怒', '难过', '笑死', '离谱', '不可思议', 
                        '崩溃', '感动', '心疼', '无语', '绝了', '天呐']
        for word in emotion_words:
            if word in content:
                score += 2
        
        # 故事性词汇加分
        story_markers = ['后来', '结果', '没想到', '突然', '原来', '其实',
                        '然后', '最后', '最终', '才发现', '才知道']
        for marker in story_markers:
            if marker in content:
                score += 1
        
        # 金句特征加分
        if '?' in content or '？' in content:  # 提问
            score += 1
        if len(content) < 100 and ('是' in content or '不是' in content):  # 短句观点
            score += 1
        
        # 长度适中加分（太长或太短都不好）
        if 50 < len(content) < 300:
            score += 1
        
        snippets.append({
            'speaker': speaker,
            'content': content[:500],  # 截断太长的
            'position': match.start(),
            'score': score,
            'length': len(content)
        })
    
    # 按分数排序，取前N个
    snippets.sort(key=lambda x: x['score'], reverse=True)
    return snippets[:max_snippets]

def identify_speakers(snippets: List[Dict]) -> List[str]:
    """识别说话人列表"""
    speakers = set()
    for s in snippets:
        speakers.add(s['speaker'])
    return list(speakers)

def extract_topics(text: str) -> List[str]:
    """简单提取可能的话题关键词"""
    # 这里可以用更复杂的方法，先用简单的
    # 找重复出现的名词短语
    words = re.findall(r'[\u4e00-\u9fa5]{2,6}', text)
    from collections import Counter
    word_freq = Counter(words)
    
    # 过滤常见词
    stop_words = {'我们', '这个', '那个', '什么', '就是', '觉得', '知道',
                  '没有', '可以', '但是', '因为', '所以', '然后', '现在',
                  '今天', '一个', '这样', '那样', '他们', '你们', '自己'}
    
    topics = []
    for word, count in word_freq.most_common(30):
        if word not in stop_words and count >= 3 and len(word) >= 2:
            topics.append(word)
    
    return topics[:10]

def build_prompt_for_ai(
    speakers: List[str],
    topics: List[str],
    top_snippets: List[Dict],
    episode_type: str  # 'trio' 或 'duo'
) -> str:
    """
    构建给AI的prompt
    """
    
    # 构建精华片段文本
    snippets_text = "\n\n".join([
        f"【{s['speaker']}】{s['content'][:200]}..."
        for s in top_snippets[:MAX_CHUNKS_FOR_AI]
    ])
    
    if episode_type == 'trio':
        style_guide = """
风格要求（三人节目）：
- 开头：用悬疑感/冲击感强的场景切入，制造"这怎么可能"的效果
- 中间：故事梗概，突出转折和人性冲突，像悬疑剧预告片
- 爆点：提炼最震撼的细节，挑战认知底线
- 结尾：抛出一个引发共鸣的互动问题
- 语气：犀利、带节奏感、有情绪张力
"""
    else:  # duo
        style_guide = """
风格要求（双人节目）：
- 开头：从具体生活细节切入，越小越好
- 中间：展现两人的分歧/冲突，层层深入
- 升华：从具体事件聊到关系本质、人生态度
- 结尾：用对比式互动引导听众站队
- 语气：细腻、有温度、带思考感
"""
    
    prompt = f"""你是一个资深播客公众号文案写手。请根据以下节目精华片段，撰写一篇吸引听众的公众号推送文案。

【节目信息】
参与人：{', '.join(speakers)}
话题关键词：{', '.join(topics[:5])}
节目类型：{'三人闲谈' if episode_type == 'trio' else '双人对话'}

【精华片段】
{snippets_text}

{style_guide}

【输出格式】
1. 标题（10-15字，有冲击力）
2. 导语（1-2段，抓人眼球的开场）
3. 正文（故事梗概 + 亮点提炼，分段清晰）
4. 互动环节（引导评论的问题）

请直接输出文案内容，不需要解释。"""
    
    return prompt

def save_prompt_for_manual(prompt: str, output_path: str):
    """保存prompt，供用户手动复制到AI工具"""
    with open(output_path, 'w', encoding='utf-8') as f:
        f.write("=" * 60 + "\n")
        f.write("请将以下内容复制到 Claude/ChatGPT 等AI工具生成文案：\n")
        f.write("=" * 60 + "\n\n")
        f.write(prompt)
        f.write("\n\n")
        f.write("=" * 60 + "\n")
        f.write("生成后，将结果保存到 output/final_article.md\n")
        f.write("=" * 60 + "\n")

def main():
    import argparse
    
    parser = argparse.ArgumentParser(description='播客公众号文案生成器')
    parser.add_argument('transcript', help='逐字稿文件路径')
    parser.add_argument('--type', choices=['trio', 'duo'], default='trio',
                       help='节目类型：trio(三人)或duo(双人)')
    parser.add_argument('--output', '-o', default='output',
                       help='输出目录')
    
    args = parser.parse_args()
    
    # 检查文件
    if not os.path.exists(args.transcript):
        print(f"错误：找不到文件 {args.transcript}")
        sys.exit(1)
    
    # 创建输出目录
    output_dir = Path(args.output)
    output_dir.mkdir(exist_ok=True)
    
    print(f"📖 正在读取逐字稿: {args.transcript}")
    text = read_transcript(args.transcript)
    print(f"   共 {len(text)} 字")
    
    print("\n🔍 正在分析内容...")
    
    # 提取精华
    snippets = extract_dialogue_snippets(text)
    print(f"   提取到 {len(snippets)} 个对话片段")
    
    speakers = identify_speakers(snippets)
    print(f"   识别到说话人: {', '.join(speakers)}")
    
    topics = extract_topics(text)
    print(f"   话题关键词: {', '.join(topics[:5])}")
    
    # 构建prompt
    print(f"\n✍️  正在生成AI提示词...")
    prompt = build_prompt_for_ai(speakers, topics, snippets, args.type)
    
    # 保存中间结果
    analysis_path = output_dir / 'analysis.json'
    with open(analysis_path, 'w', encoding='utf-8') as f:
        json.dump({
            'speakers': speakers,
            'topics': topics,
            'top_snippets': snippets[:10]
        }, f, ensure_ascii=False, indent=2)
    print(f"   分析结果已保存: {analysis_path}")
    
    # 保存prompt
    prompt_path = output_dir / 'prompt_for_ai.txt'
    save_prompt_for_manual(prompt, prompt_path)
    print(f"   AI提示词已保存: {prompt_path}")
    
    print("\n" + "=" * 60)
    print("下一步：")
    print(f"1. 打开 {prompt_path}")
    print("2. 将内容复制到 Claude/ChatGPT/DeepSeek 等AI工具")
    print("3. 将生成的文案保存到 output/final_article.md")
    print("=" * 60)

if __name__ == '__main__':
    main()
