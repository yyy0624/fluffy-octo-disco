# Git 最简使用说明

线上仓库：**https://github.com/yyy0624/fluffy-octo-disco**（公开仓库，本机 `origin` 已配置好）

## 1. 只做一次：把代码推到 GitHub

在本项目文件夹里打开终端（Git Bash 或 PowerShell），执行两行：

```bash
git push -u origin master
git push -u origin dev
```

第一次推送会弹出 GitHub 登录窗口，用浏览器里的 GitHub 账号登录授权即可。
若没弹窗而是要求输入密码：到 GitHub 右上角头像 → Settings → Developer settings → Personal access tokens → Tokens (classic) → Generate new token，勾选 `repo`，生成后把 `ghp_...` 粘贴当密码用。

推送完成后刷新仓库页面，应能看到代码、40+ 次提交，分支下拉里有 `master` 和 `dev`。

## 2. 在别的电脑上下载

```bash
git clone https://github.com/yyy0624/fluffy-octo-disco.git
cd fluffy-octo-disco
```

默认就是稳定版 `master`；要开发版执行 `git checkout dev`。以后更新进入目录执行 `git pull`。

## 3. 备注

- `master` = 可部署稳定版，`dev` = 开发版，累计 40+ 次有效提交。
- `.env`、密钥、日志、备份、上传图片已被 `.gitignore` 排除；下载后按《部署与访问说明.md》自行生成配置，不会泄露线上密钥。
- 查看提交记录：`git log --oneline --graph --decorate --all`
