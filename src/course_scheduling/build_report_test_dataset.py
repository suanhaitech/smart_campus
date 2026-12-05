import pandas as pd

# =====================================
# 文件
# =====================================

student_file = "教学班学生构成情况中间表1.xlsx"
course_file = "courses_canonical_debug-1.xlsx"

# =====================================
# 读取
# =====================================

df_student = pd.read_excel(student_file)
df_course = pd.read_excel(course_file)

# =====================================
# 标准化教学班
# =====================================

student_classes = (
    df_student["教学班"]
    .dropna()
    .astype(str)
    .str.strip()
)

course_classes = (
    df_course["教学班"]
    .dropna()
    .astype(str)
    .str.strip()
)

student_set = set(student_classes)
course_set = set(course_classes)

# =====================================
# 匹配情况统计
# =====================================

unmatched_classes = sorted(student_set - course_set)

print(f"学生构成表教学班数: {len(student_set)}")
print(f"课程表教学班数: {len(course_set)}")
print(f"未匹配教学班数: {len(unmatched_classes)}")

if unmatched_classes:
    print("\n未匹配教学班如下：")
    for cls in unmatched_classes:
        print(cls)
else:
    print("\n所有教学班均成功匹配。")

# =====================================
# 筛选课程
# =====================================

result = df_course[
    df_course["教学班"]
    .astype(str)
    .str.strip()
    .isin(student_set)
].copy()

# =====================================
# 输出测试数据集
# =====================================

output_file = "report_test_dataset.xlsx"

result.to_excel(
    output_file,
    index=False
)

print(f"\n筛选后课程数: {len(result)}")
print(f"测试数据输出: {output_file}")

# =====================================
# 输出未匹配教学班
# =====================================

if unmatched_classes:

    unmatched_df = pd.DataFrame({
        "未匹配教学班": unmatched_classes
    })

    unmatched_file = "unmatched_teaching_classes.xlsx"

    unmatched_df.to_excel(
        unmatched_file,
        index=False
    )

    print(f"未匹配教学班已输出: {unmatched_file}")