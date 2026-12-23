# Git 分支结构、提交历史与远程仓库推送说明

## 1. 分支策略

| 分支 | 用途 |
|---|---|
| `master` | 稳定可部署版本，仅接收来自 `dev` 的 `--no-ff` 合并提交 |
| `dev` | 日常开发、部署加固与验收材料整理分支，按模块提交 |

仓库已配置 `.gitignore`，排除 `.env`、密钥、虚拟环境、`__pycache__`、运行日志、上传图片、数据库与备份压缩包、WorkBuddy 工作区数据及文档转换中间产物，确保敏感信息与运行态文件不入库。

## 2. 提交统计与历史

- 累计有效提交：30 次以上，均写明具体改动内容，无 "update" / "fix" 一类空泛信息。
- 两次 `dev → master` 合并节点，分别对应「核心功能 v1.0」与「部署加固与验收材料」。

查看提交历史与分支结构：

```bash
git log --oneline --graph --decorate --all
git branch -v
git shortlog -sn
```

提交历史截图建议：执行 `git log --oneline --graph --decorate --all --max-count=40` 后截取完整输出；再执行 `git branch -v` 截取分支结构。

## 3. 推送到 GitHub / Gitee 远程仓库

当前仓库为本地初始化状态（未绑定远程地址，因未提供账号凭据）。按任务书要求在 GitHub 或 Gitee 创建空仓库后执行：

```bash
git remote add origin https://github.com/<用户名>/plant-atlas.git
# 或 Gitee：git remote add origin https://gitee.com/<用户名>/plant-atlas.git
git push -u origin master
git push -u origin dev
```

验证：`git remote -v`、`git branch -a` 应同时显示 `master` 与 `dev`，远程仓库提交历史与本地一致。

## 4. 验收材料对应

| 任务书要求 | 落实情况 |
|---|---|
| 建立 master 与 dev 分支 | 已建立，功能在 dev 开发后 `--no-ff` 合并回 master |
| .gitignore 排除密钥、依赖、日志 | 已配置并核验 `.env`、密钥、`.venv`、`logs/*.log` 等均被忽略 |
| 提交信息写明改动内容 | 每次提交均按模块与改动点命名 |
| 累计不少于 20 次有效提交 | 30 次以上，包含真实文件增量（非空提交） |
| 验收材料：仓库链接、git log 截图、分支结构说明 | 推送后补仓库链接与 `git log` 截图；本文提供分支结构说明 |
