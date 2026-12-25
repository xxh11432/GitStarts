package com.githubstars.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.githubstars.entity.Tag;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;

@Mapper
public interface TagMapper extends BaseMapper<Tag> {

    @Select("SELECT topics FROM repositories WHERE topics IS NOT NULL AND (#{active}=0 OR in_catalog=1)")
    List<String> selectTopicArrays(@Param("active") boolean active);
}
