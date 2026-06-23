# 切换到脚本所在目录，确保 *.ko 和 *.o 的 glob 能找到模块文件
cd "$(dirname "$0")"

echo "开始加载算法"

for o_file in *.o; do
    # 如果没有找到任何 .ko 文件，则退出
    [ -e "$o_file" ] || continue

    # 提取模块名（去掉 .ko 后缀）
    mod_name=$(basename "$o_file" .bpf.o)

    # 检查模块是否已经加载
    if sudo bpftool struct_ops show | grep -wq "$mod_name"; then
        echo "模块 $mod_name 已经加载，跳过"
        continue
    fi
    echo -n "正在加载模块 $mod_name ... "
    sudo bpftool struct_ops register $o_file
done

# 遍历当前目录下所有 .ko 文件
for ko_file in *.ko; do
    # 如果没有找到任何 .ko 文件，则退出
    [ -e "$ko_file" ] || continue

    # 提取模块名（去掉 .ko 后缀）
    mod_name=$(basename "$ko_file" .ko)

    # 检查模块是否已经加载
    if lsmod | grep -wq "^$mod_name"; then
        echo "模块 $mod_name 已经加载，跳过"
        continue
    fi

    echo -n "正在加载模块 $ko_file ... "
    if insmod "$ko_file" 2>/dev/null; then
        echo "成功"
    else
        echo "失败"
        # 可选：显示错误原因
        insmod "$ko_file" 2>&1 | head -1
    fi
done

