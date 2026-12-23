# Git 最简使用说明

## 1. 只做一次：把本地仓库传到线上（Gitee / GitHub）

先在 Gitee 或 GitHub 网页上新建一个**空仓库**（不要勾选 README / .gitignore），然后在项目文件夹里打开终端执行：

```bash
git remote add origin https://gitee.com/你的用户名/plant-atlas.git
git push -u origin master
git push -u origin dev
```

> GitHub 把地址换成 `https://github.com/你的用户名/plant-atlas.git` 即可。

## 2. 在别的电脑上下载项目

```bash
git clone https://gitee.com/你的用户名/plant-atlas.git
cd plant-atlas
```

默认就是稳定版 `master`；如需开发版执行 `git checkout dev`。
以后要更新代码，进入项目目录执行：

```bash
git pull
```

## 3. 备注

- `master` = 可部署稳定版，`dev` = 开发版，累计 36 次有效提交。
- `.env`、密钥、日志、备份、图片上传目录已被 `.gitignore` 排除；下载后需按《部署与访问说明.md》自行生成配置（不会泄露线上密钥）。
- 查看提交记录：`git log --oneline --graph --decorate --all`
